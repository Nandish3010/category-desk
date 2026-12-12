"""Phone-line simulator: drives the REAL /twilio/stream endpoint exactly as Twilio would.

What is real: the Twilio Media Streams JSON protocol (connected/start/media/stop, 20 ms mu-law frames sent in
real time, `clear`/`mark` handling), the server codec and resampling, Gemini Live, tool calls, DB writes,
barge-in. What is simulated: the PSTN leg. The caller audio is Gemini-TTS speech, mixed with procedurally
generated road / dock noise at a set SNR, band-limited to 300-3400 Hz and mu-law companded, as a phone line would.

Usage:  uv run python scripts/phone_sim.py --levels clean,15,10,5 --runs 3
Needs GEMINI_API_KEY in /Users/NS/build-with-gemini/.env (loaded here; never printed).
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import contextlib
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

import httpx
import numpy as np
from dotenv import load_dotenv

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))
load_dotenv(APP_DIR.parent / ".env", override=False)

from categorydesk import audio_codec as codec  # noqa: E402
from categorydesk import config  # noqa: E402

SIM_AUDIO = APP_DIR / "sim_audio"
TTS_VOICE = os.environ.get("TTS_VOICE", "hi-IN-Chirp3-HD-Charon")  # Cloud Text-to-Speech; only used when sim_audio/ lacks a line
FRAME = 160  # 20 ms at 8 kHz
FRAME_S = 0.02

# What the caller says (Hinglish). `tts` is what is synthesised (Devanagari reads more naturally than Roman Hindi);
# `ref` is the Roman reference used to compare against what Gemini transcribed.
LINES = {
    "L1": {"ref": "Haan bhaiya, Ramesh bol raha hoon, traffic mein phasa hoon, 11 baje tak pahunchunga",
           "tts": "हाँ भैया, रमेश बोल रहा हूँ, ट्रैफिक में फँसा हूँ, ग्यारह बजे तक पहुँचूँगा।"},
    "L2": {"ref": "Haan, 11:30 kar do", "tts": "हाँ, ग्यारह तीस कर दो।"},
    "L3": {"ref": "Aur gaadi mein sirf 80 carton hain", "tts": "और गाड़ी में सिर्फ़ अस्सी कार्टन हैं।"},
    "L4": {"ref": "Haan sahi hai", "tts": "हाँ, सही है।"},
}  # fmt: skip
SCRIPT = ["L1", "L2", "L3", "L4"]
# Short yes answers, played when the agent's turn ends with a question / read-back (Harbor reads back and waits for a spoken yes before any write).
LINES["Y1"] = {"ref": "Haan, kar do", "tts": "हाँ, कर दो।"}
LINES["Y2"] = {"ref": "Haan, theek hai", "tts": "हाँ, ठीक है।"}
YES_LINES = ["Y1", "Y2"]
QUESTION_RE = re.compile(r"(de dun|de doon|kar dun|kar doon|kar du|karun|karu|kar dein|theek hai|sahi hai|sahi\b|confirm|shall i|should i|\bok\b|okay)\W*$")
TTS_STYLE = "a tired truck driver talking on a phone from a noisy highway, quick and casual"


# ---------------- caller speech (Gemini TTS, cached) ----------------


def _wav_path(name: str) -> Path:
    return SIM_AUDIO / f"{name}.wav"


def ensure_tts() -> None:
    """Caller speech is cached in sim_audio/. Missing lines are synthesised with Cloud Text-to-Speech (hi-IN Chirp3-HD voice, ADC auth)."""
    SIM_AUDIO.mkdir(exist_ok=True)
    missing = [k for k in LINES if not _wav_path(k).exists()]
    if not missing:
        return
    import google.auth
    import google.auth.transport.requests

    creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    creds.refresh(google.auth.transport.requests.Request())
    project = os.environ.get("GOOGLE_CLOUD_PROJECT", "category-desk-1210-5423")
    for k in missing:
        r = httpx.post(
            "https://texttospeech.googleapis.com/v1/text:synthesize",
            headers={"Authorization": f"Bearer {creds.token}", "x-goog-user-project": project},
            json={"input": {"text": LINES[k]["tts"]}, "voice": {"languageCode": "hi-IN", "name": TTS_VOICE},
                  "audioConfig": {"audioEncoding": "LINEAR16", "sampleRateHertz": 24000, "speakingRate": 1.1}},
            timeout=60,
        )
        r.raise_for_status()
        pcm = base64.b64decode(r.json()["audioContent"])[44:]  # strip the WAV header Cloud TTS prepends
        with wave.open(str(_wav_path(k)), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(24000)
            w.writeframes(pcm)


def _bandpass_fir(taps: int = 129, lo: float = 300.0, hi: float = 3400.0, rate: float = 8000.0) -> np.ndarray:
    n = np.arange(taps) - (taps - 1) / 2
    def lp(fc):
        return 2 * fc / rate * np.sinc(2 * fc / rate * n)
    return (lp(hi) - lp(lo)) * np.blackman(taps)


_BP = _bandpass_fir()


def bandlimit(x: np.ndarray) -> np.ndarray:
    return np.convolve(x, _BP, mode="same")


def load_speech(name: str, target_rms: float = 2800.0) -> tuple[np.ndarray, float]:
    """Cached WAV (24 kHz) -> 8 kHz float samples, silence-trimmed, band-limited, scaled to a voiced RMS."""
    with wave.open(str(_wav_path(name)), "rb") as w:
        pcm = w.readframes(w.getnframes())
    x = np.frombuffer(codec.resample(pcm, 24000, 8000), dtype="<i2").astype(np.float64)
    x = bandlimit(x)
    win = 160
    env = np.sqrt(np.convolve(x**2, np.ones(win) / win, mode="same"))
    voiced = np.where(env > 0.04 * env.max())[0]
    x = x[voiced[0] : voiced[-1] + 1]
    mask = np.sqrt(np.convolve(x**2, np.ones(win) / win, mode="same")) > 0.1 * np.max(np.abs(x))
    rms = float(np.sqrt(np.mean(x[mask] ** 2)))
    x = x * (target_rms / rms)
    return x, target_rms


# ---------------- procedural noise (8 kHz) ----------------


def _onepole_lp(x: np.ndarray, fc: float, rate: float = 8000.0) -> np.ndarray:
    """One-pole low-pass via FFT convolution with its exponential impulse response."""
    a = np.exp(-2 * np.pi * fc / rate)
    k = (1 - a) * a ** np.arange(int(8 / (1 - a)))
    size = 1 << int(np.ceil(np.log2(len(x) + len(k))))
    return np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(k, size), size)[: len(x)]


def _tone(freqs_amps, n, rate=8000.0, vibrato=0.0, rng=None):
    t = np.arange(n) / rate
    out = np.zeros(n)
    ph = 0.0 if vibrato == 0 else vibrato * np.sin(2 * np.pi * 5 * t)
    for f, a in freqs_amps:
        out += a * np.sin(2 * np.pi * f * t + ph)
    return out


def road_noise(seconds: float, rng: np.random.Generator, rate: int = 8000) -> np.ndarray:
    """Engine/tyre broadband rumble with passing-vehicle swells and truck horns."""
    n = int(seconds * rate)
    base = _onepole_lp(rng.standard_normal(n), 1100) + 0.6 * _onepole_lp(rng.standard_normal(n), 300)
    slow = 0.75 + 0.25 * np.tanh(_onepole_lp(rng.standard_normal(n), 0.6) * 25)
    sig = base * slow
    swell_src = _onepole_lp(rng.standard_normal(n), 900)
    idx = np.arange(n)
    for _ in range(int(seconds / 7)):  # passing vehicles: ~2 s swell
        c, w = rng.integers(0, n), int(1.0 * rate)
        sig += 1.2 * np.exp(-0.5 * ((idx - c) / w) ** 2) * swell_src
    sig = sig / np.sqrt(np.mean(sig**2))
    t = 0.0
    while t < seconds - 1:  # horns: two-tone, harmonics, vibrato, peaks ~2.5x the rumble RMS
        t += rng.uniform(3.0, 7.0)
        d = rng.uniform(0.3, 0.9)
        i0, m = int(t * rate), int(d * rate)
        if i0 + m >= n:
            break
        f0 = rng.choice([410.0, 440.0, 480.0])
        h = _tone([(f0, 1.0), (f0 * 1.25, 0.8), (2 * f0, 0.5), (3 * f0, 0.3)], m, vibrato=0.4)
        env = np.minimum(1, np.minimum(np.arange(m), m - np.arange(m)) / (0.03 * rate))
        sig[i0 : i0 + m] += 2.5 * h * env / np.sqrt(np.mean(h**2))
    return bandlimit(sig)


def dock_noise(seconds: float, rng: np.random.Generator, rate: int = 8000) -> np.ndarray:
    """Machinery hum (100 Hz + harmonics), forklift reverse beeps, occasional metallic clangs."""
    n = int(seconds * rate)
    hum = _tone([(100 * k, 1.0 / k) for k in range(1, 11)], n) * (0.8 + 0.2 * np.sin(2 * np.pi * 0.3 * np.arange(n) / rate))
    hiss = _onepole_lp(rng.standard_normal(n), 700) * 0.8
    sig = hum / np.sqrt(np.mean(hum**2)) + hiss / np.sqrt(np.mean(hiss**2)) * 0.7
    t = rng.uniform(0, 3)
    while t < seconds - 1:  # reverse-beep bursts: ~1 kHz, 0.35 s on / 0.35 s off, 5-6 s per burst
        for _ in range(int(rng.uniform(6, 9))):
            i0, m = int(t * rate), int(0.35 * rate)
            if i0 + m >= n:
                break
            tone = _tone([(980, 1.0), (2940, 0.33), (4900 % 3800, 0.1)], m)
            env = np.minimum(1, np.minimum(np.arange(m), m - np.arange(m)) / (0.01 * rate))
            sig[i0 : i0 + m] += 3.0 * tone * env / np.sqrt(np.mean(tone**2))
            t += 0.7
        t += rng.uniform(3, 6)
    t = rng.uniform(1, 4)
    while t < seconds - 1:  # clangs
        i0, m = int(t * rate), int(0.25 * rate)
        if i0 + m >= n:
            break
        tt = np.arange(m) / rate
        clang = (rng.standard_normal(m) * 0.7 + np.sin(2 * np.pi * 1800 * tt) + 0.6 * np.sin(2 * np.pi * 2650 * tt)) * np.exp(-tt / 0.06)
        sig[i0 : i0 + m] += 3.5 * clang / np.sqrt(np.mean(clang**2))
        t += rng.uniform(3, 7)
    return bandlimit(sig)


def make_noise(kind: str, seconds: float, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    if kind == "road":
        x = road_noise(seconds, rng)
    elif kind == "dock":
        x = dock_noise(seconds, rng)
    else:
        x = (road_noise(seconds, rng) + dock_noise(seconds, rng)) / np.sqrt(2)
    return x / np.sqrt(np.mean(x**2))  # unit RMS


# ---------------- one simulated call ----------------


def mulaw_b64(frame: np.ndarray) -> str:
    pcm = np.clip(np.rint(frame), -32768, 32767).astype("<i2").tobytes()
    return base64.b64encode(codec.mulaw_encode(pcm)).decode()


class SimCall:
    def __init__(self, port: int, snr_db: float | None, noise_kind: str, seed: int, barge_in: bool, agent="harbor", cp="DRV-07",
                 task_id: str | None = None):
        self.port, self.snr_db, self.barge_in, self.task_id = port, snr_db, barge_in, task_id
        self.agent, self.cp = agent, cp
        self.noise = make_noise(noise_kind, 150.0, seed) if snr_db is not None else None
        self.noise_gain = 0.0
        self.noise_pos = 0
        self.speech = {k: load_speech(k)[0] for k in LINES}
        if snr_db is not None:
            self.noise_gain = 2800.0 / (10 ** (snr_db / 20))
        self.pending = np.zeros(0)  # caller speech samples not yet sent
        self.speech_started_at: float | None = None
        self.speech_ended_at: float | None = None
        self.sending_speech = False
        self.out_frames = 0
        self.stop_sending = False
        # agent side
        self.agent_audio: list[tuple[float, int]] = []  # (t, mulaw bytes)
        self.play_until = 0.0
        self.clears: list[float] = []
        self.marks = 0
        self.closed_at: float | None = None
        self.t_start = 0.0

    def say(self, name: str) -> None:
        self.pending = self.speech[name].copy()
        self.speech_started_at = None
        self.speech_ended_at = None
        self.sending_speech = True

    def _next_frame(self) -> np.ndarray:
        f = np.zeros(FRAME)
        if len(self.pending):
            chunk = self.pending[:FRAME]
            f[: len(chunk)] = chunk
            self.pending = self.pending[FRAME:]
            if self.speech_started_at is None:
                self.speech_started_at = time.monotonic()
            if len(self.pending) == 0:
                self.speech_ended_at = time.monotonic()
                self.sending_speech = False
        if self.noise is not None:
            n = len(self.noise)
            idx = (self.noise_pos + np.arange(FRAME)) % n
            f = f + self.noise_gain * self.noise[idx]
            self.noise_pos = (self.noise_pos + FRAME) % n
        return f

    async def sender(self, ws) -> None:
        t0 = time.monotonic()
        n = 0
        while not self.stop_sending:
            frame = self._next_frame()
            msg = {"event": "media", "sequenceNumber": str(n + 2), "streamSid": self.sid,
                   "media": {"track": "inbound", "chunk": str(n + 1), "timestamp": str(n * 20), "payload": mulaw_b64(frame)}}  # fmt: skip
            await ws.send(json.dumps(msg))
            n += 1
            self.out_frames = n
            delay = t0 + n * FRAME_S - time.monotonic()
            if delay > 0:
                await asyncio.sleep(delay)

    async def receiver(self, ws) -> None:
        try:
            async for raw in ws:
                m = json.loads(raw)
                now = time.monotonic()
                ev = m.get("event")
                if ev == "media":
                    nbytes = len(base64.b64decode(m["media"]["payload"]))
                    self.agent_audio.append((now, nbytes))
                    self.play_until = max(self.play_until, now) + nbytes / 8000.0
                elif ev == "clear":
                    self.clears.append(now)
                    self.play_until = now
                elif ev == "mark":
                    self.marks += 1
                    await ws.send(json.dumps({"event": "mark", "streamSid": self.sid, "mark": m["mark"]}))
        except Exception:  # noqa: BLE001
            pass
        self.closed_at = time.monotonic()

    def last_agent_audio_t(self) -> float | None:
        return self.agent_audio[-1][0] if self.agent_audio else None

    async def wait_agent_done(self, after: float, quiet: float = 1.3, timeout: float = 30.0) -> bool:
        """Agent has produced audio after `after`, playback drained, and nothing new for `quiet` s."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.closed_at:
                return True
            last = self.last_agent_audio_t()
            now = time.monotonic()
            if last and last > after and now > self.play_until and now - last > quiet:
                return True
            await asyncio.sleep(0.05)
        return False

    def first_audio_after(self, t: float) -> float | None:
        for ts, _ in self.agent_audio:
            if ts > t:
                return ts
        return None

    def agent_asked(self, debug_get, need_readback: bool = False) -> bool:
        """True when the agent's last finished utterance ends with a question or read-back that wants a yes."""
        dbg = debug_get(self.sid)
        said = [t["text"].strip() for t in (dbg or {}).get("transcript", []) if t["role"] == "agent"]
        if not said:
            return False
        tail = said[-1][-90:].lower()
        if need_readback and not re.search(r"\d|\b(assi|asi|assee|eighty|carton|cartons|कार्टन|अस्सी)\b", tail):
            return False
        return tail.rstrip().endswith(("?", "？")) or bool(QUESTION_RE.search(tail))

    async def exchange(self, line: str, barge: bool, debug_get, tools_seen: int) -> dict:
        clears_before = len(self.clears)
        playing_at_start = time.monotonic() < self.play_until
        self.say(line)
        while self.sending_speech and not self.closed_at:
            await asyncio.sleep(0.01)
        speech_start, speech_end = self.speech_started_at, self.speech_ended_at
        resp_t = None
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline and not self.closed_at:
            resp_t = self.first_audio_after(speech_end)
            if resp_t:
                break
            await asyncio.sleep(0.02)
        turn = {"line": line, "ref": LINES[line]["ref"], "barge_in": bool(barge and playing_at_start),
                "latency_ms": round((resp_t - speech_end) * 1000) if resp_t else None}
        if turn["barge_in"]:
            cl = [c for c in self.clears[clears_before:] if c >= speech_start]
            turn["barge_clear_ms"] = round((cl[0] - speech_start) * 1000) if cl else None
            turn["agent_audio_after_clear_ms"] = None
        if resp_t:
            await self.wait_agent_done(after=speech_end)
        await asyncio.sleep(0.3)  # let the final transcript line land
        dbg = debug_get(self.sid)
        turn["tool_calls"] = (len(dbg["tools"]) if dbg else 0) - tools_seen
        return turn

    async def run(self, debug_get) -> dict:
        import websockets

        turns: list[dict] = []
        self.sid = "MZ" + base64.b16encode(os.urandom(8)).decode().lower()
        from categorydesk import telephony

        url = f"ws://127.0.0.1:{self.port}/twilio/stream"
        sig = telephony.twilio_signature(SIM_TWILIO_TOKEN, url, {})  # the server now always validates the carrier signature
        async with websockets.connect(url, max_size=None, additional_headers={"X-Twilio-Signature": sig}) as ws:
            self.t_start = time.monotonic()
            await ws.send(json.dumps({"event": "connected", "protocol": "Call", "version": "1.0.0"}))
            await ws.send(json.dumps({"event": "start", "sequenceNumber": "1", "streamSid": self.sid,
                "start": {"streamSid": self.sid, "accountSid": "ACsim", "callSid": "CAsim", "tracks": ["inbound"],
                          "mediaFormat": {"encoding": "audio/x-mulaw", "sampleRate": 8000, "channels": 1},
                          "customParameters": {"agent": self.agent, "counterparty": self.cp,
                                               **({"task_id": self.task_id} if self.task_id else {})}}}))  # fmt: skip
            send_t = asyncio.create_task(self.sender(ws))
            recv_t = asyncio.create_task(self.receiver(ws))
            tools_seen = 0
            try:
                # greeting: agent speaks first
                got_greeting = False
                for i, line in enumerate(SCRIPT):
                    barge = self.barge_in and i == 0
                    if i == 0:
                        deadline = time.monotonic() + 30
                        while not self.agent_audio and time.monotonic() < deadline and not self.closed_at:
                            await asyncio.sleep(0.02)
                        got_greeting = bool(self.agent_audio)
                        self.t_greeting = self.agent_audio[0][0] - self.t_start if got_greeting else None
                        if barge and got_greeting:
                            # let the agent talk for ~1.2 s of playback, then talk over it
                            while time.monotonic() < self.agent_audio[0][0] + 1.2 and not self.closed_at:
                                await asyncio.sleep(0.02)
                        elif got_greeting:
                            await self.wait_agent_done(after=self.t_start)
                    if self.closed_at:
                        break
                    turn = await self.exchange(line, barge, debug_get, tools_seen)
                    tools_seen += turn["tool_calls"]
                    turns.append(turn)
                    # Realistic caller: if the agent's turn ended with a question / read-back ("de dun?", "sahi?", "confirm?"), answer it with a
                    # short natural yes (same noise, same line) before moving on in the script. After the last script line only a read-back that names a quantity is answered (not 'anything else?').
                    last_line = i == len(SCRIPT) - 1
                    for k in range(2):
                        if self.closed_at or not self.agent_asked(debug_get, need_readback=last_line):
                            break
                        turn = await self.exchange(YES_LINES[(i + k) % len(YES_LINES)], False, debug_get, tools_seen)
                        turn["confirm"] = True
                        tools_seen += turn["tool_calls"]
                        turns.append(turn)
                    if self.closed_at:
                        break
                # let the agent finish its closing; then hang up like a caller would
                await self.wait_agent_done(after=time.monotonic() - 1, quiet=2.0, timeout=8.0)
                if not self.closed_at:
                    await ws.send(json.dumps({"event": "stop", "streamSid": self.sid}))
                    for _ in range(300):  # server closes after memory write
                        if self.closed_at:
                            break
                        await asyncio.sleep(0.05)
            finally:
                self.stop_sending = True
                await asyncio.gather(send_t, return_exceptions=True)
                recv_t.cancel()
                with contextlib.suppress(Exception):
                    await ws.close()
        return {"turns": turns, "total_clears": len(self.clears), "frames_sent": self.out_frames,
                "greeting_ms": round(self.t_greeting * 1000) if getattr(self, "t_greeting", None) else None,
                "clears_t": [round(c - self.t_start, 2) for c in self.clears],
                "agent_audio_s": round(sum(b for _, b in self.agent_audio) / 8000, 1)}  # fmt: skip


# ---------------- server + orchestration ----------------

SIM_TWILIO_TOKEN = "phone-sim-local-token"  # throw-away value for the local simulator server only


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server:
    def __init__(self) -> None:
        self.port = free_port()
        self.tmp = tempfile.TemporaryDirectory()
        self.proc: subprocess.Popen | None = None
        self.base = f"http://127.0.0.1:{self.port}"

    def __enter__(self) -> Server:
        env = {**os.environ, "MODE": "live", "TELEPHONY_DEBUG": "1", "TELEPHONY_ENABLED": "1", "TWILIO_AUTH_TOKEN": SIM_TWILIO_TOKEN, "STORE": "sqlite",
               "DB_PATH": str(Path(self.tmp.name) / "sim.db"), "PYTHONUNBUFFERED": "1"}  # fmt: skip
        self.log = open(Path(self.tmp.name) / "server.log", "w")  # noqa: SIM115
        self.proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "categorydesk.main:app", "--host", "127.0.0.1",
                                      "--port", str(self.port), "--log-level", "warning"],
                                     cwd=APP_DIR, env=env, stdout=self.log, stderr=subprocess.STDOUT)  # fmt: skip
        for _ in range(100):
            try:
                if httpx.get(f"{self.base}/api/state", timeout=1).status_code == 200:
                    return self
            except Exception:  # noqa: BLE001
                time.sleep(0.2)
        raise RuntimeError("server did not start: " + Path(self.log.name).read_text()[-500:])

    def __exit__(self, *a) -> None:
        if self.proc:
            self.proc.terminate()
            with contextlib.suppress(Exception):
                self.proc.wait(timeout=10)
        self.tmp.cleanup()

    def reset(self) -> None:
        httpx.post(f"{self.base}/api/reset", headers={"X-Demo-Passcode": os.environ.get("DEMO_PASSCODE", "")}, timeout=10).raise_for_status()

    def add_task(self) -> str:
        """Compass would delegate this call via create_task; the sim inserts the same row into the sim DB."""
        import sqlite3

        goal = ("Call driver Ramesh about PO-2041 (PawPure, 100 cartons, dock slot tomorrow 10:00): confirm ETA and "
                "quantity, reschedule to a free slot if he is late, flag any short shipment, tell the warehouse.")
        con = sqlite3.connect(Path(self.tmp.name) / "sim.db")
        con.execute("INSERT INTO tasks (id, agent, counterparty_id, goal, status, created_by, ts) VALUES (?,?,?,?,?,?,?)",
                    ("TSK-SIM01", "harbor", "DRV-07", goal, "open", "compass", time.strftime("%Y-%m-%dT%H:%M:%S")))
        con.commit()
        con.close()
        return "TSK-SIM01"

    def debug(self, sid: str) -> dict | None:
        calls = httpx.get(f"{self.base}/twilio/debug/calls", timeout=5).json()
        return next((c for c in calls if c["stream_sid"] == sid), None)

    def outcome(self) -> dict:
        st = httpx.get(f"{self.base}/api/state", timeout=10).json()
        po = next(p for p in st["pos"] if p["id"] == "PO-2041")
        resched = po["status"] == "rescheduled" and (po.get("slot_start") or "").startswith("11:30")
        short = [a for a in st["approvals"] if "80" in json.dumps(a["payload"]) and "PO-2041" in json.dumps(a["payload"])
                 and a.get("rule", "").startswith("inward.")]  # fmt: skip
        return {"po_status": po["status"], "po_slot": po.get("slot_start"), "rescheduled_1130": bool(resched),
                "short_shipment_approval": bool(short), "success": bool(resched and short)}  # fmt: skip


def run_one(server: Server, level: str, run_idx: int, noise_kind: str, barge_in: bool, seed: int, with_task: bool = True) -> dict:
    snr = None if level == "clean" else float(level)
    server.reset()
    task_id = server.add_task() if with_task else None
    sim = SimCall(server.port, snr, noise_kind if snr is not None else "none", seed, barge_in, task_id=task_id)
    t0 = time.monotonic()
    res = asyncio.run(sim.run(server.debug))
    # call_ended lands after the memory write (a Flash call); give it a moment
    dbg = None
    for _ in range(100):
        dbg = server.debug(sim.sid)
        if dbg and dbg["ended"]:
            break
        time.sleep(0.1)
    res.update({"level": level, "run": run_idx, "noise": noise_kind if snr is not None else "none", "barge_in_run": barge_in,
                "duration_s": round(time.monotonic() - t0, 1), "outcome": server.outcome(),
                "server_latency_ms": (dbg or {}).get("server_latency_ms", []),
                "tools": [t["name"] for t in (dbg or {}).get("tools", [])],
                "tool_log": [{"name": t["name"], "args": t.get("args"), "result": t.get("result")} for t in (dbg or {}).get("tools", [])],
                "errors": (dbg or {}).get("errors", []),
                "heard": [t["text"] for t in (dbg or {}).get("transcript", []) if t["role"] == "caller"],
                "agent_said": [t["text"] for t in (dbg or {}).get("transcript", []) if t["role"] == "agent"]})  # fmt: skip
    return res


NOISE_PLAN = ["road", "dock", "mixed"]  # run 1, 2, 3; run 3 is also the barge-in run


def run_matrix(levels: list[str], runs: int, log=print, with_task: bool = True, barge_runs: int = 1) -> list[dict]:
    ensure_tts()
    out = []
    with Server() as server:
        for li, level in enumerate(levels):
            for r in range(runs):
                kind = NOISE_PLAN[r % len(NOISE_PLAN)]
                barge = r >= runs - barge_runs  # the last `barge_runs` runs of each level are barge-in runs
                log(f"[{level} dB] run {r + 1}/{runs} noise={kind if level != 'clean' else 'none'} barge_in={barge}")
                res = run_one(server, level, r + 1, kind, barge, seed=1000 * (li + 1) + r, with_task=with_task)
                lat = [t["latency_ms"] for t in res["turns"]]
                log(f"    latency_ms={lat} success={res['outcome']['success']} clears={res['total_clears']} tools={len(res['tools'])}")
                out.append(res)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--levels", default="clean")
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--out", default="")
    ap.add_argument("--barge-runs", type=int, default=1, help="how many of the runs per level (the last ones) are barge-in runs")
    ap.add_argument("--no-task", action="store_true", help="do not pre-create the delegated Compass task (Harbor must know the PO itself)")
    a = ap.parse_args()
    if not config.get_settings().live_ready:
        sys.exit("No model backend: use Vertex (ADC) or set GEMINI_API_KEY")
    res = run_matrix(a.levels.split(","), a.runs, with_task=not a.no_task, barge_runs=a.barge_runs)
    if a.out:
        Path(a.out).write_text(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
