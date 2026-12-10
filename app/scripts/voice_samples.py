"""Records Live voice samples on the configured backend (Vertex AI asia-south1, gemini-3.8-live) and prints the median F0 (pitch)
of each as proof of the voice's gender (about 85-155 Hz male, 165-255 Hz female).

Usage: uv run python scripts/voice_samples.py                       # each agent's configured voice and line -> reports/voice_samples/vertex/<agent>_v3.wav
       uv run python scripts/voice_samples.py --vertex-candidates   # male and female candidate voices (Hinglish line), plus the English Compass line for female ones
A voice the model rejects is reported as REJECTED (no silent fallback). Credentials: ADC (gcloud auth application-default login); no key is read.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import wave
from pathlib import Path

import numpy as np

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))

from google.genai import types  # noqa: E402

from categorydesk import agents, config  # noqa: E402

OUT = APP_DIR / "reports" / "voice_samples"
VERTEX_OUT = OUT / "vertex"
MALE = ["Charon", "Puck", "Orus", "Fenrir", "Iapetus", "Algenib", "Umbriel"]
FEMALE = ["Kore", "Aoede", "Leda", "Despina", "Sulafat", "Achernar"]
HINGLISH = "Namaste ji! Category Desk se baat ho rahi hai. Kal ke delivery ka time confirm karna tha, aap abhi kahan tak pahunche hain?"
ENGLISH = "Good morning. This is Compass from Category Desk. Treats are down twelve percent over four weeks, and I have a plan I would like to walk you through."
PROMPTS = {  # per configured agent (used when no --voice list is given)
    "beacon": HINGLISH, "anchor": HINGLISH, "harbor": HINGLISH, "compass": ENGLISH,
}


def median_f0(pcm: bytes, sr: int = 24000) -> float:
    """Median fundamental frequency over voiced frames (autocorrelation, 60-400 Hz)."""
    x = np.frombuffer(pcm, dtype="<i2").astype(np.float64)
    n, hop = int(0.04 * sr), int(0.02 * sr)
    lo, hi = int(sr / 400), int(sr / 60)
    out = []
    for i in range(0, len(x) - n, hop):
        f = x[i:i + n] - x[i:i + n].mean()
        if np.sqrt((f**2).mean()) < 600:
            continue
        ac = np.correlate(f, f, "full")[n - 1:]
        if ac[0] <= 0:
            continue
        k = lo + int(np.argmax(ac[lo:hi]))
        if ac[k] / ac[0] > 0.45:
            out.append(sr / k)
    return float(np.median(out)) if out else 0.0


async def sample(label: str, voice: str, lang: str | None, line: str, out_dir: Path, persona: str = "") -> tuple[bool, str]:
    s = config.get_settings()
    client = config.genai_client(live=True)
    cfg = types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice)),
            language_code=lang or None,
        ),
        system_instruction=types.Content(parts=[types.Part(text=(persona + "\n\n" if persona else "") +
                                                           "You are on a phone call. Say exactly the line you are given, naturally, in an Indian accent, nothing else.")]),
    )
    pcm = bytearray()
    try:
        async with client.aio.live.connect(model=s.model_live, config=cfg) as sess:
            await sess.send_client_content(turns=types.Content(role="user", parts=[types.Part(text=f"Say this line: {line}")]), turn_complete=True)
            async with asyncio.timeout(30):
                async for msg in sess.receive():
                    sc = msg.server_content
                    if sc and sc.model_turn:
                        for p in sc.model_turn.parts or []:
                            if p.inline_data and p.inline_data.data:
                                pcm += p.inline_data.data
                    if sc and sc.turn_complete:
                        break
    except Exception as e:
        msg = str(e)
        tag = "REJECTED " if ("1007" in msg or "voice" in msg.lower()) else ""
        return False, f"{tag}{type(e).__name__}: {msg[:200]}"
    if not pcm:
        return False, "no audio"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{label}_v3.wav"
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(bytes(pcm))
    return True, f"{path.name} {len(pcm) / 48000:.1f}s median F0 {median_f0(bytes(pcm)):.0f} Hz"


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--agents", default="beacon,anchor,harbor,compass", help="record each agent's configured voice and line")
    ap.add_argument("--vertex-candidates", action="store_true", help="record the male and female candidate voices into reports/voice_samples/vertex/")
    ap.add_argument("--emotion", action="store_true", help="before/after samples per vendor agent (Hinglish and English line) into reports/voice_samples/vertex/")
    ap.add_argument("--all-voices", action="store_true", help="with --vertex-candidates: also record every male and female candidate (Hinglish line)")
    a = ap.parse_args()
    s = config.get_settings()
    print(f"live model: {s.model_live} ({'Vertex ' + s.location_live if s.vertex else 'API key'})", flush=True)
    if a.emotion:
        from categorydesk import vendor_prompts as vp

        lines = {
            "beacon": ("Arre wah, Isha ji, ye toh bahut badhiya khabar hai, congratulations! Acha, ab ek baat batao, licence ki copy kab tak mil jayegi?",
                       "Oh no, I'm so sorry about the delay, Isha. Let me sort it out for you today. Can you tell me which invoice it is?"),
            "anchor": ("Haan ji Sunil ji, namaste! Diwali ka stock sunke bahut khushi hui. Dekhiye, 28 percent se neeche main nahi aa sakta, par payment mein kuch kar sakte hain.",
                       "Hello Sunil, good to hear you! Look, I really can't go below twenty-eight percent, but let's see what else I can do on payment."),
            "harbor": ("Arre bhaiya, namaste! Traffic mein ho? Koi baat nahi, dhyan se chalna. 11:30 ka slot khali hai, de dun?",
                       "Oh no, stuck in traffic? Don't worry, take your time. The eleven-thirty slot is free, shall I book it for you?"),
        }
        for ag in ("beacon", "anchor", "harbor"):
            voice, lang = agents.voice_for(ag)
            base = agents.persona_style(ag) + "\n\n" + vp.HUMAN_SPEECH
            for kind, persona in (("neutral", base), ("emotion", base + "\n\n" + vp.EXPRESSION)):
                for tag, line in zip(("", "_en"), lines[ag], strict=True):
                    ok, info = await sample(f"{ag}_{kind}{tag}", voice, lang, line, VERTEX_OUT, persona)
                    print(f"{ag:7s} {kind:8s}{tag or '   '} ok={ok} {info}", flush=True)
        return
    if a.vertex_candidates:
        if a.all_voices:
            for gender, voices in (("male", MALE), ("female", FEMALE)):
                for v in voices:
                    ok, info = await sample(f"hinglish_{gender}_{v}", v, "hi-IN", HINGLISH, VERTEX_OUT)
                    print(f"{gender:6s} {v:10s} hi-IN  ok={ok} {info}", flush=True)
        for v in ("Sulafat", "Despina", "Achernar"):  # the user chose Beacon/Anchor/Harbor voices; only Compass is still open
            ok, info = await sample(f"compass_english_{v}", v, "en-IN", ENGLISH, VERTEX_OUT)
            print(f"female {v:10s} en-IN  ok={ok} {info}", flush=True)
        return
    for ag in a.agents.split(","):
        v = agents.voice_for(ag)
        persona = agents.persona_style(ag)
        if ag != "compass":
            from categorydesk import vendor_prompts as vp

            persona += "\n\n" + vp.HUMAN_SPEECH
        ok, info = await sample(ag, v[0], v[1], PROMPTS[ag], VERTEX_OUT, persona)
        print(f"{ag:8s} voice={v[0]:10s} lang={v[1] or '-':6s} ok={ok} {info}", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
