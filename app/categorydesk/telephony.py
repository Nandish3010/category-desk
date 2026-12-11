"""Telephony bridge: Twilio Media Streams (and Exotel Voicebot) <-> the existing call engine.

The phone leg is adapted into a duck-typed WebSocket (`PhoneWS`) and handed to the SAME `main.ws_call`
handler the browser uses, so agents, tools, memory, events, approvals, latency measurement and
barge-in behave identically. This module only does protocol and audio conversion:

  phone  -> engine : base64 mu-law 8 kHz  -> PCM16 16 kHz binary frames (+ a synthetic `start`)
  engine -> phone  : PCM16 24 kHz frames  -> mu-law 8 kHz `media` messages; `interrupted` -> `clear`

Endpoints
  POST /twilio/voice?agent=harbor&counterparty=DRV-07   TwiML <Connect><Stream> (signature checked
                                                        when TWILIO_AUTH_TOKEN is set)
  WS   /twilio/stream                                   Twilio Media Streams (bidirectional)
  WS   /exotel/stream                                   Exotel Voicebot stream (base64 PCM16 8 kHz;
                                                        written from Exotel's documented format, not
                                                        yet exercised against a live Exotel account)
  GET  /twilio/debug/calls                              last calls' server-side telemetry; only when
                                                        TELEPHONY_DEBUG=1 (used by scripts/phone_sim.py)

Security (the phone leg has no browser passcode, so the carrier itself must be authenticated):
  TELEPHONY_ENABLED=1 is required (default off: /twilio/voice returns 404 and the stream sockets are refused with 1008).
  Twilio: TWILIO_AUTH_TOKEN is required and X-Twilio-Signature is always validated (fail closed when the token is unset).
  Exotel: EXOTEL_STREAM_KEY is required and must match the `key` query parameter of the stream URL (hmac.compare_digest;
  fail closed when unset). The demo passcode is never injected: the bridge marks its socket `trusted` once authenticated.

Env: TELEPHONY_ENABLED, TWILIO_AUTH_TOKEN, EXOTEL_STREAM_KEY, PUBLIC_BASE_URL (e.g.
https://category-desk-xyz.a.run.app, used to build the wss URL and to validate signatures behind a proxy).
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import os
import time
from collections import deque
from typing import Any
from urllib.parse import parse_qsl, urlsplit
from xml.sax.saxutils import quoteattr

from fastapi import APIRouter, HTTPException, Request, Response, WebSocket, WebSocketDisconnect

from . import audio_codec as codec

router = APIRouter()

DEFAULT_AGENT = "harbor"
DEFAULT_COUNTERPARTY = "DRV-07"
OUT_FRAME_MS = 20

CALL_LOG: deque[dict[str, Any]] = deque(maxlen=50)  # server-side telemetry per stream (debug endpoint)


# ---------------- signature validation ----------------


def twilio_signature(auth_token: str, url: str, params: dict[str, str] | None = None) -> str:
    """X-Twilio-Signature: base64(HMAC-SHA1(token, url + sorted(key+value) ...))."""
    data = url + "".join(f"{k}{v}" for k, v in sorted((params or {}).items()))
    return base64.b64encode(hmac.new(auth_token.encode(), data.encode(), hashlib.sha1).digest()).decode()


def validate_signature(auth_token: str, url: str, params: dict[str, str] | None, signature: str | None) -> bool:
    if not signature:
        return False
    return hmac.compare_digest(twilio_signature(auth_token, url, params), signature)


def _auth_token() -> str:
    return os.environ.get("TWILIO_AUTH_TOKEN", "").strip()


def enabled() -> bool:
    return os.environ.get("TELEPHONY_ENABLED", "").strip().lower() in ("1", "true", "yes", "on")


def _exotel_key_ok(given: str | None) -> bool:
    want = os.environ.get("EXOTEL_STREAM_KEY", "").strip()
    return bool(want) and hmac.compare_digest(want.encode(), (given or "").encode())


def _public_base(headers, fallback_scheme: str, fallback_host: str) -> str:
    env = os.environ.get("PUBLIC_BASE_URL", "").strip().rstrip("/")
    if env:
        return env
    proto = headers.get("x-forwarded-proto", "").split(",")[0].strip() or fallback_scheme
    host = headers.get("x-forwarded-host", "").split(",")[0].strip() or headers.get("host") or fallback_host
    return f"{proto}://{host}"


def _url_variants(base: str, path_qs: str) -> list[str]:
    """Twilio signs the URL it called; behind proxies the scheme can differ, so try http/https/wss."""
    host = urlsplit(base).netloc
    return [f"{s}://{host}{path_qs}" for s in ("https", "wss", "http", "ws")]


# ---------------- TwiML ----------------


def build_twiml(wss_url: str, parameters: dict[str, str]) -> str:
    params = "".join(f"<Parameter name={quoteattr(k)} value={quoteattr(v)}/>" for k, v in parameters.items())
    return f'<?xml version="1.0" encoding="UTF-8"?><Response><Connect><Stream url={quoteattr(wss_url)}>{params}</Stream></Connect></Response>'


@router.post("/twilio/voice")
async def twilio_voice(request: Request):
    from . import agents

    if not enabled():
        raise HTTPException(status_code=404)
    raw = (await request.body()).decode()
    form = dict(parse_qsl(raw, keep_blank_values=True))
    token = _auth_token()
    if not token:
        raise HTTPException(status_code=403, detail="Twilio auth token is not configured")  # fail closed
    sig = request.headers.get("x-twilio-signature")
    qs = request.url.query
    path_qs = request.url.path + (f"?{qs}" if qs else "")
    base = _public_base(request.headers, request.url.scheme, request.url.netloc)
    if not any(validate_signature(token, u, form, sig) for u in _url_variants(base, path_qs)):
        raise HTTPException(status_code=403, detail="invalid Twilio signature")
    q = request.query_params
    agent = q.get("agent") or form.get("agent") or DEFAULT_AGENT
    cp = q.get("counterparty") or q.get("counterparty_id") or form.get("counterparty") or DEFAULT_COUNTERPARTY
    if agent not in agents.AGENTS:
        raise HTTPException(status_code=400, detail=f"unknown agent {agent}")
    base = _public_base(request.headers, request.url.scheme, request.url.netloc)
    wss = urlsplit(base)._replace(scheme="wss" if base.startswith("https") else "ws", path="/twilio/stream", query="").geturl()
    xml = build_twiml(wss, {"agent": agent, "counterparty": cp})
    return Response(content=xml, media_type="text/xml")


# ---------------- the phone side as a WebSocket ----------------


class PhoneWS:
    """Duck-typed starlette WebSocket for `main.ws_call`: receive / send_json / send_bytes / accept / close.

    proto "twilio": mu-law 8 kHz, camelCase keys (streamSid).  proto "exotel": PCM16 8 kHz, snake_case keys.
    """

    def __init__(self, phone: WebSocket, proto: str, log: dict[str, Any]):
        self.phone = phone
        self.proto = proto
        self.log = log
        self.stream_sid = ""
        self.queue: asyncio.Queue[dict] = asyncio.Queue()
        self.up = codec.Resampler(8000, 16000)
        self.down = codec.Resampler(24000, 8000)
        self.marks = 0
        self.seq = 0
        self.closed = False
        self.trusted = False  # set by _serve once the carrier is authenticated: main.ws_call then skips the browser passcode
        self.t0 = time.monotonic()

    # --- engine-facing (what ws_call / session.iter_client / live.py use) ---
    async def accept(self) -> None:
        return None

    async def receive(self) -> dict:
        return await self.queue.get()

    async def send_json(self, msg: dict) -> None:
        t = msg.get("type")
        if t == "interrupted":
            self.log["interrupted"].append(round(time.monotonic() - self.t0, 3))
            self.down = codec.Resampler(24000, 8000)
            await self._send_phone(self._clear_msg())
        elif t == "latency":
            self.log["server_latency_ms"].append(msg["ms"])
        elif t == "call_started":
            self.log["call_id"] = msg["call_id"]
        elif t == "tool":
            self.log["tools"].append({"name": msg["name"], "args": msg["args"], "result": msg["result"]})
        elif t == "transcript" and msg.get("final"):
            self.log["transcript"].append({"role": msg["role"], "text": msg["text"]})
        elif t == "error":
            self.log["errors"].append(msg.get("message", ""))
        elif t == "call_ended":
            self.log["ended"] = True

    async def send_bytes(self, data: bytes) -> None:
        pcm8 = self.down.feed(data)
        if not pcm8:
            return
        if self.proto == "twilio":
            payload, frame = codec.mulaw_encode(pcm8), 8000 * OUT_FRAME_MS // 1000  # 160 bytes / 20 ms
        else:
            payload, frame = pcm8, 2 * 8000 * OUT_FRAME_MS // 1000  # 320 bytes / 20 ms
        for i in range(0, len(payload), frame):
            await self._send_phone(self._media_msg(payload[i : i + frame]))
        self.marks += 1
        await self._send_phone(self._mark_msg(f"a{self.marks}"))
        self.log["audio_bytes_out"] += len(payload)
        self.log.setdefault("first_audio_at", round(time.monotonic() - self.t0, 3))

    async def close(self, *a: Any, **k: Any) -> None:
        self.closed = True
        try:
            await self.phone.close()
        except Exception:
            pass

    # --- phone-facing ---
    def _sid_key(self) -> str:
        return "streamSid" if self.proto == "twilio" else "stream_sid"

    def _media_msg(self, payload: bytes) -> dict:
        b64 = base64.b64encode(payload).decode()
        if self.proto == "twilio":
            return {"event": "media", "streamSid": self.stream_sid, "media": {"payload": b64}}
        self.seq += 1
        return {"event": "media", "stream_sid": self.stream_sid, "sequence_number": self.seq, "media": {"payload": b64}}

    def _mark_msg(self, name: str) -> dict:
        return {"event": "mark", self._sid_key(): self.stream_sid, "mark": {"name": name}}

    def _clear_msg(self) -> dict:
        return {"event": "clear", self._sid_key(): self.stream_sid}

    async def _send_phone(self, msg: dict) -> None:
        if self.closed:
            return
        try:
            await self.phone.send_text(json.dumps(msg))
        except Exception:
            self.closed = True

    def decode_inbound(self, payload_b64: str) -> bytes:
        raw = base64.b64decode(payload_b64)
        pcm8 = codec.mulaw_decode(raw) if self.proto == "twilio" else raw
        return self.up.feed(pcm8)

    async def pump(self) -> None:
        """Read the phone socket, feed the engine queue."""
        try:
            while True:
                text = await self.phone.receive_text()
                try:
                    m = json.loads(text)
                except ValueError:
                    continue
                ev = m.get("event")
                if ev == "media":
                    media = m.get("media") or {}
                    if media.get("track", "inbound") != "inbound" or not media.get("payload"):
                        continue
                    pcm = self.decode_inbound(media["payload"])
                    self.log["audio_bytes_in"] += len(pcm)
                    await self.queue.put({"type": "websocket.receive", "bytes": pcm})
                elif ev == "mark":
                    self.log["marks_echoed"] += 1
                elif ev == "stop":
                    break
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            await self.queue.put({"type": "websocket.disconnect"})


async def _serve(phone: WebSocket, proto: str) -> None:
    if not enabled():
        await phone.close(code=1008)
        return
    if proto == "twilio":
        token = _auth_token()
        sig = phone.headers.get("x-twilio-signature")
        base = _public_base(phone.headers, "wss", phone.url.netloc)
        path_qs = phone.url.path + (f"?{phone.url.query}" if phone.url.query else "")
        if not token or not any(validate_signature(token, u, {}, sig) for u in _url_variants(base, path_qs)):
            await phone.close(code=1008)
            return
    elif not _exotel_key_ok(phone.query_params.get("key")):
        await phone.close(code=1008)
        return
    await phone.accept()

    # Wait for `start` (Twilio first sends `connected`).
    start: dict[str, Any] | None = None
    try:
        while start is None:
            m = json.loads(await phone.receive_text())
            if m.get("event") == "start":
                start = m
            elif m.get("event") == "stop":
                return
    except (WebSocketDisconnect, RuntimeError, ValueError):
        return

    body = start.get("start") or {}
    sid = body.get("streamSid") or body.get("stream_sid") or start.get("streamSid") or start.get("stream_sid") or ""
    params = {**dict(phone.query_params), **(body.get("customParameters") or body.get("custom_parameters") or {})}
    log: dict[str, Any] = {
        "proto": proto, "stream_sid": sid, "call_sid": body.get("callSid") or body.get("call_sid"),
        "agent": params.get("agent") or DEFAULT_AGENT,
        "counterparty": params.get("counterparty") or params.get("counterparty_id") or DEFAULT_COUNTERPARTY,
        "call_id": None, "server_latency_ms": [], "interrupted": [], "tools": [], "transcript": [],
        "errors": [], "audio_bytes_in": 0, "audio_bytes_out": 0, "marks_echoed": 0, "ended": False,
    }  # fmt: skip
    CALL_LOG.append(log)

    pws = PhoneWS(phone, proto, log)
    pws.stream_sid = sid
    pws.trusted = True  # authenticated above; the demo passcode is NOT injected
    await pws.queue.put({"type": "websocket.receive", "text": json.dumps(
        {"type": "start", "agent": log["agent"], "counterparty_id": log["counterparty"], "task_id": params.get("task_id")})})  # fmt: skip
    pump = asyncio.create_task(pws.pump())
    try:
        from .main import ws_call  # late import: main includes this router

        await ws_call(pws)  # type: ignore[arg-type]
    finally:
        pump.cancel()
        await asyncio.gather(pump, return_exceptions=True)
        await pws.close()


@router.websocket("/twilio/stream")
async def twilio_stream(ws: WebSocket) -> None:
    await _serve(ws, "twilio")


@router.websocket("/exotel/stream")
async def exotel_stream(ws: WebSocket) -> None:
    await _serve(ws, "exotel")


@router.get("/twilio/debug/calls")
def debug_calls():
    if os.environ.get("TELEPHONY_DEBUG", "") != "1":
        raise HTTPException(status_code=404)
    return list(CALL_LOG)
