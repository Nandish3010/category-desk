"""List models available to GEMINI_API_KEY that support the Live API (bidiGenerateContent).

Runs only when GEMINI_API_KEY is set. Prints model names, nothing else; never prints the key.
"""

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)

key = os.environ.get("GEMINI_API_KEY", "").strip()
if not key:
    sys.exit(0)

from google import genai  # noqa: E402

client = genai.Client(api_key=key)
for m in client.models.list():
    if "bidiGenerateContent" in (m.supported_actions or []):
        print(m.name)
