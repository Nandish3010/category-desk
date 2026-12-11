"""Generates the two landing-page Hinglish clips on Gemini Live (Vertex AI, asia-south1) with the same voices as the cards
(Anchor = Puck, Harbor = Charon), writes raw wavs to a work dir, then ffmpeg trims silence and encodes mp3 into public/audio/.
Run from /Users/NS/build-with-gemini/app:
  GOOGLE_CLOUD_PROJECT=category-desk-1210-5423 uv run python ../landing/scripts/gen_hinglish.py [anchor|harbor] [--variant N] [--transcribe]
Auth: local gcloud ADC. Lines are passed in Roman script so English business words stay English."""
import argparse, asyncio, os, subprocess, wave
from pathlib import Path
from google import genai
from google.genai import types

PROJECT = os.environ.get("GOOGLE_CLOUD_PROJECT", "category-desk-1210-5423")
LIVE_MODEL, TEXT_MODEL = "gemini-3.8-live", "gemini-3.8-flash"
AUDIO = Path(__file__).resolve().parent.parent / "public" / "audio"
WORK = Path(os.environ.get("HINGLISH_WORK", "/private/tmp/claude-502/s/083338548481/scratchpad/hinglish"))

CLIPS = {
    "anchor": ("Puck", "Rohit ji, main samajh raha hoon, but 26 percent margin pe yeh deal work nahi karegi. "
                       "Agar aap homepage banner le lete ho, toh hum 28 pe close kar sakte hain. Deal?"),
    "harbor": ("Charon", "Bhaiya, aapki gaadi abhi kahan pahunchi? Warehouse pe 11:30 ka slot book hai, dock number 3. "
                         "Invoice aur e-way bill ready rakhna, GRN turant ho jayega."),
}
CLIPS.update({  # English "Play voice" clips: key -> (voice, line); output file is <key minus -en>.mp3
    "beacon-en": ("Kore", "Hi Priya, this is Beacon from the category team. Your GST and trademark papers are in, thank you. We only need the FSSAI licence now, and you can go live by Friday."),
    "anchor-en": ("Puck", "Rohit, I hear you on margin. Twenty-six doesn't work for us, but if you take the homepage banner and twenty-five day payment terms, we can close at twenty-eight today."),
    "harbor-en": ("Charon", "Hello Sharma ji, quick one on PO 2041. Your truck is booked for the eleven-thirty slot at dock three. Please keep the invoice and e-way bill ready so the GRN is done the same day."),
})
EN_INSTR = ("You are a warm, friendly Indian business professional on a phone call. Say the user's line word for word, nothing added, "
            "in English with a natural, warm Indian accent. Human, relaxed pace.")
INSTR = [
    "You are a procurement professional from Delhi/Mumbai on a phone call. Repeat the user's line word for word, nothing added. "
    "Speak natural Hinglish with an Indian accent, warm and human: Hindi sentence flow, but every English word in the line "
    "(margin, deal, homepage banner, slot, invoice, e-way bill, GRN, dock, percent, but, work, close) is pronounced as plain English, "
    "never translated or Hindi-ised. Do not say the line in pure Hindi and do not translate anything.",
    "Say exactly this line, verbatim, like a real Indian businessperson code-switching between Hindi and English mid-sentence. "
    "English words stay English with an Indian English accent; Hindi words stay Hindi. Warm, relaxed, conversational pace. Never translate.",
]


async def gen(name: str, variant: int) -> Path:
    voice, line = CLIPS[name]
    client = genai.Client(vertexai=True, project=PROJECT, location="asia-south1")
    cfg = types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice))),
        system_instruction=types.Content(parts=[types.Part(text=EN_INSTR if name.endswith("-en") else INSTR[variant % len(INSTR)])]),
    )
    pcm = bytearray()
    async with client.aio.live.connect(model=LIVE_MODEL, config=cfg) as s:
        await s.send_client_content(turns=types.Content(role="user", parts=[types.Part(text=line)]), turn_complete=True)
        async with asyncio.timeout(60):
            async for m in s.receive():
                sc = m.server_content
                if sc and sc.model_turn:
                    for p in sc.model_turn.parts or []:
                        if p.inline_data and p.inline_data.data:
                            pcm += p.inline_data.data
                if sc and sc.turn_complete:
                    break
    WORK.mkdir(parents=True, exist_ok=True)
    wav = WORK / f"{name}_v{variant}.wav"
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(bytes(pcm))
    print(f"{wav} {len(pcm)/48000:.1f}s")
    return wav


def encode(wav: Path, name: str) -> Path:
    """Trim leading/trailing silence, normalise to about -17 LUFS, 24 kHz mono 48 kbps mp3 (same as the other clips)."""
    sil = "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05"
    af = f"{sil},areverse,{sil},areverse,loudnorm=I=-17:TP=-1.5:LRA=11"
    out = WORK / (f"{name[:-3]}.mp3" if name.endswith("-en") else f"{name}-hinglish.mp3")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-af", af, "-ar", "24000", "-ac", "1", "-b:a", "48k", str(out)], check=True)
    return out


async def transcribe(mp3: Path) -> str:
    client = genai.Client(vertexai=True, project=PROJECT, location="global")
    r = await client.aio.models.generate_content(model=TEXT_MODEL, contents=[
        types.Part.from_bytes(data=mp3.read_bytes(), mime_type="audio/mpeg"),
        "Transcribe this audio exactly as spoken, in Roman script. Write Hindi words in Roman transliteration and English words in normal "
        "English spelling. Then on a new line list which words were spoken in English and say whether the clip is Hinglish, pure Hindi or pure English."])
    return r.text


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("name", choices=list(CLIPS)); ap.add_argument("--variant", type=int, default=0)
    ap.add_argument("--transcribe", action="store_true"); ap.add_argument("--install", action="store_true")
    a = ap.parse_args()
    mp3 = WORK / (f"{a.name[:-3]}.mp3" if a.name.endswith("-en") else f"{a.name}-hinglish.mp3")
    if not a.install:  # --install only copies the last generated mp3 into public/audio
        mp3 = encode(await gen(a.name, a.variant), a.name)
    print(mp3)
    if a.transcribe:
        print(await transcribe(mp3))
    if a.install:
        (AUDIO / mp3.name).write_bytes(mp3.read_bytes()); print("installed", AUDIO / mp3.name)

asyncio.run(main())
