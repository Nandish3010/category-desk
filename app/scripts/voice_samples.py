"""Real short Live connect per agent with its configured voice + language_code; saves a WAV sample.

Usage: uv run python scripts/voice_samples.py [--agents beacon,anchor,harbor,compass] [--voice NAME --lang CODE]
Loads GEMINI_API_KEY from the repo .env (never printed). Each call is one short greeting (~10 s of audio).
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import wave
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))

from google import genai  # noqa: E402
from google.genai import types  # noqa: E402

from categorydesk import agents, config  # noqa: E402

OUT = APP_DIR / "reports" / "voice_samples"
PROMPTS = {
    "beacon": "Greet Karan from PawPure warmly in Hinglish, say you are Beacon from Category Desk, and ask about the FSSAI licence. Two short sentences.",
    "anchor": "Greet Karan from PawPure warmly in Hinglish, say you are Anchor from Category Desk, and say you want to talk about margins and payment terms. Two short sentences.",
    "harbor": "Greet Ramesh the driver in Hinglish, say you are Harbor from Category Desk, and ask where the truck is. Two short sentences.",
    "compass": "Greet the category manager in clear professional English, say you are Compass, and say treats are down 12 percent this week. Two short sentences.",
}


async def sample(agent_id: str, voice: str, lang: str | None) -> tuple[bool, str]:
    s = config.get_settings()
    client = genai.Client(api_key=s.api_key, http_options=types.HttpOptions(api_version="v1beta"))
    persona = agents.persona_style(agent_id)
    cfg = types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice)),
            language_code=lang or None,
        ),
        system_instruction=types.Content(parts=[types.Part(text=persona + " You are on a phone call. Speak exactly as asked, briefly.")]),
    )
    pcm = bytearray()
    try:
        async with client.aio.live.connect(model=s.model_live, config=cfg) as sess:
            await sess.send_client_content(
                turns=types.Content(role="user", parts=[types.Part(text=PROMPTS[agent_id])]), turn_complete=True)
            async with asyncio.timeout(25):
                async for msg in sess.receive():
                    sc = msg.server_content
                    if sc and sc.model_turn:
                        for p in sc.model_turn.parts or []:
                            if p.inline_data and p.inline_data.data:
                                pcm += p.inline_data.data
                    if sc and sc.turn_complete:
                        break
    except Exception as e:
        return False, f"{type(e).__name__}: {str(e)[:200]}"
    if not pcm:
        return False, "no audio"
    path = OUT / f"{agent_id}_{voice}.wav"
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(bytes(pcm))
    return True, f"{path.name} {len(pcm) / 48000:.1f}s"


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--agents", default="beacon,anchor,harbor,compass")
    ap.add_argument("--voice", default="")
    ap.add_argument("--lang", default="__cfg__")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    for ag in a.agents.split(","):
        v = a.voice or agents.VOICES[ag]["voice"]
        lang = agents.VOICES[ag]["language_code"] if a.lang == "__cfg__" else a.lang
        ok, info = await sample(ag, v, lang)
        print(f"{ag:8s} voice={v:22s} lang={lang or '-':6s} ok={ok} {info}", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
