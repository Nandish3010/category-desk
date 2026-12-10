#!/usr/bin/env python3
"""Chirp 3 Instant Custom Voice helper (Cloud Text-to-Speech v1beta1, Google Cloud billing only).

Subcommands:
  create  - generateVoiceCloningKey from voice/ref_trim.wav + voice/consent_24k.wav
  synth   - synthesize text (or the 4 demo clips) with the saved cloning key

Auth: `gcloud auth print-access-token` (ADC account). No API keys.
The cloning key is read from / written to voice/nandish_voice.json (chmod 600) and never printed.
"""
import argparse
import base64
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import wave

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
VOICE = os.path.join(ROOT, "voice")
KEYFILE = os.path.join(VOICE, "nandish_voice.json")
PROJECT = os.environ.get("GCP_PROJECT", "category-desk-1210-5423")
ACCOUNT = os.environ.get("GCP_ACCOUNT", "")
BASE = "https://texttospeech.googleapis.com/v1beta1"
CONSENT = ("I am the owner of this voice and I consent to Google using this voice "
           "to create a synthetic voice model.")

CLIPS = {
    "anchor_negotiation": ("en-IN", "I hear you on the margin, but at twelve percent we can't hold the shelf space. Meet me at fifteen, and I'll lock in the festive endcap for six weeks."),
    "harbor_logistics": ("en-IN", "Quick update: the Bhiwandi shipment left at six. It'll reach the Bangalore warehouse by Thursday noon, and I've booked the unloading slot."),
    "compass_pitch": ("en-IN", "Welcome aboard! Your brand fits beautifully with our pet parents. Let's start with a launch bundle and a homepage spotlight this weekend."),
    "hinglish_test": ("en-IN", "Arre bhai, stock toh kal tak aa jayega, but price thoda adjust karna padega. Chalo, deal final karte hain?"),
}


def token():
    return subprocess.check_output(["gcloud", "auth", "print-access-token", f"--account={ACCOUNT}"], text=True).strip()


def post(path, body):
    req = urllib.request.Request(
        f"{BASE}/{path}", data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {token()}", "x-goog-user-project": PROJECT,
                 "Content-Type": "application/json; charset=utf-8"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        msg = e.read().decode(errors="replace")
        raise SystemExit(f"HTTP {e.code}: {msg[:1500]}") from e


def load_key():
    return json.load(open(KEYFILE))["voice_cloning_key"]


def cmd_create(a):
    ref = base64.b64encode(open(a.ref, "rb").read()).decode()
    con = base64.b64encode(open(a.consent, "rb").read()).decode()
    body = {
        "reference_audio": {"audio_config": {"audio_encoding": "LINEAR16"}, "content": ref},
        "voice_talent_consent": {"audio_config": {"audio_encoding": "LINEAR16"}, "content": con},
        "consent_script": CONSENT,
        "language_code": a.lang,
    }
    resp = post("voices:generateVoiceCloningKey", body)
    key = resp.get("voiceCloningKey")
    if not key:
        raise SystemExit(f"No voiceCloningKey in response (keys: {list(resp)})")
    meta = {"voice_cloning_key": key, "created": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "language_code": a.lang, "source": os.path.basename(a.ref),
            "endpoint": "texttospeech v1beta1 voices:generateVoiceCloningKey", "project": PROJECT}
    fd = os.open(KEYFILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(meta, f, indent=2)
    os.chmod(KEYFILE, 0o600)
    print(f"Key created ({len(key)} chars) -> {KEYFILE} [redacted]")


def synth_one(key, lang, text, out):
    body = {"input": {"text": text},
            "voice": {"language_code": lang, "voice_clone": {"voice_cloning_key": key}},
            "audioConfig": {"audioEncoding": "LINEAR16", "sampleRateHertz": 24000}}
    resp = post("text:synthesize", body)
    audio = base64.b64decode(resp["audioContent"])
    os.makedirs(os.path.dirname(out), exist_ok=True)
    open(out, "wb").write(audio)
    with wave.open(out) as w:
        print(f"{os.path.basename(out)}: {w.getnframes()/w.getframerate():.2f}s {w.getframerate()}Hz ch={w.getnchannels()}")


def cmd_synth(a):
    key = load_key()
    outdir = os.path.join(VOICE, "clips")
    if a.text:
        synth_one(key, a.lang, a.text, a.out or os.path.join(outdir, "custom.wav"))
        return
    for name, (lang, text) in CLIPS.items():
        synth_one(key, lang, text, os.path.join(outdir, name + ".wav"))
    if a.hi:
        synth_one(key, "hi-IN", CLIPS["hinglish_test"][1], os.path.join(outdir, "hinglish_test_hi-IN.wav"))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    s = p.add_subparsers(dest="cmd", required=True)
    c = s.add_parser("create")
    c.add_argument("--ref", default=os.path.join(VOICE, "ref_trim.wav"))
    c.add_argument("--consent", default=os.path.join(VOICE, "consent_24k.wav"))
    c.add_argument("--lang", default="en-IN")
    c.set_defaults(f=cmd_create)
    y = s.add_parser("synth")
    y.add_argument("--text")
    y.add_argument("--lang", default="en-IN")
    y.add_argument("--out")
    y.add_argument("--hi", action="store_true", help="also render hinglish clip with hi-IN")
    y.set_defaults(f=cmd_synth)
    a = p.parse_args()
    a.f(a)


if __name__ == "__main__":
    sys.exit(main())
