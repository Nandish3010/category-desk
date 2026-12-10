"""Generate the Beacon and Harbor avatars with Gemini image generation (Vertex AI), finalize, build the team sheet.

Needs Pillow (not an app dependency): run with a venv that has pillow + google-genai.
Auth: gcloud application-default credentials (no API key). Pass --api-key to use GEMINI_API_KEY from .env instead.
  gen_avatars.py gen beacon 3      # candidates -> web/avatars/candidates/beacon-N.png
  gen_avatars.py pick beacon 2     # candidate 2 -> web/avatars/beacon.webp (512x512)
  gen_avatars.py sheet             # web/avatars/team.png
Style references: web/avatars/anchor.webp (Arjun) and web/avatars/compass.webp (Meera).
"""
import functools
import io
import os
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
AV = ROOT / "app" / "web" / "avatars"
MODEL = os.environ.get("AVATAR_MODEL", "gemini-3.1-flash-image")
PROJECT = os.environ.get("AVATAR_PROJECT", "category-desk-1210-5423")
LOCATION = os.environ.get("AVATAR_LOCATION", "global")
BASE = (
    "The two attached images are STYLE references only (a man and a woman): match their exact rendering style: "
    "3D animated-film Pixar-like character, highly detailed, soft studio lighting, same face proportions, skin "
    "shading, head size and framing. Create a NEW, different character, a clearly different person from both "
    "references. Head-and-shoulders portrait, front-facing, looking at camera, centred, gentle closed-lip smile, "
    "plain solid cream (#f6f3ec) background, square image, no text, no logos, no watermark. "
)
PROMPTS = {
    "beacon": BASE + "The new character is Beacon: a young Indian woman, about 32, warm and friendly. Oval face, "
    "warm medium-brown skin, kind brown eyes, NO glasses, long black hair in a neat side braid draped over one "
    "shoulder, a small red bindi, tiny gold stud earrings. Wearing a smart-casual teal blazer over a cream "
    "kurta-style top. Approachable, welcoming expression.",
    "harbor": BASE + "The new character is Harbor: a young Indian man, about 33, practical and down-to-earth, works "
    "with truck drivers and a warehouse. Broad square-jawed face, short cropped black hair, neat moustache and "
    "otherwise clean-shaven, thick eyebrows, NO glasses, a pen tucked behind his ear. Wearing a high-visibility "
    "orange safety vest with reflective strips over a grey polo shirt. Reliable, steady expression.",
}
TEAM = [("compass", "Compass", "Category lead"), ("beacon", "Beacon", "Onboarding"),
        ("anchor", "Anchor", "Negotiation"), ("harbor", "Harbor", "Inward logistics")]


@functools.lru_cache(maxsize=1)
def client():
    from google import genai
    if "--api-key" in sys.argv:
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env")
        return genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    return genai.Client(vertexai=True, project=PROJECT, location=LOCATION)


def generate(contents, out: Path) -> bool:
    from google.genai import types
    r = client().models.generate_content(
        model=MODEL, contents=contents,
        config=types.GenerateContentConfig(response_modalities=["IMAGE"],
                                           image_config=types.ImageConfig(aspect_ratio="1:1")))
    for p in r.candidates[0].content.parts:
        if p.inline_data and p.inline_data.data:
            Image.open(io.BytesIO(p.inline_data.data)).convert("RGB").save(out)
            print("saved", out)
            return True
    print("no image returned", out)
    return False


def gen(who: str, n: int) -> None:
    refs = [Image.open(AV / f).convert("RGB").resize((1024, 1024)) for f in ("anchor.webp", "compass.webp")]
    (AV / "candidates").mkdir(exist_ok=True)
    for i in range(1, n + 1):
        generate([*refs, PROMPTS[who]], AV / "candidates" / f"{who}-{i}.png")


FRAME = (
    "Render in ONE consistent set style: 3D animated-film (Pixar-like) character with moderately stylised, "
    "realistic-leaning head proportions (not chibi, normal-sized eyes), soft studio lighting, plain solid cream "
    "#f6f3ec background, no text. Identical framing: head and upper chest only, front-facing, eyes at about 38% "
    "from the top of the frame, head height about 45% of the frame height, centred, shoulders cut off by the "
    "bottom edge, gentle closed-lip smile. "
)
CHAR = {
    "beacon": "Character: young Indian woman ~32, warm medium-brown skin, brown eyes, no glasses, long black hair in a side braid over one shoulder, small red bindi, tiny gold studs, teal blazer over cream kurta-style top.",
    "compass": "Character: the woman in the IDENTITY image (Meera, ~30): keep her face, shoulder-length straight black hair, round rose/clear glasses, small pearl earrings, black shirt. Re-render her in the set style with normal (not oversized) eyes.",
    "anchor": "Character: the man in the IDENTITY image (Arjun): keep his face, wavy swept-up black hair, light stubble, black tee under an open cream overshirt. Re-render him in the set style.",
    "harbor": "Character: Indian man ~33, broad square-jawed face, short cropped black hair, neat moustache, thick eyebrows, no glasses, pen tucked behind his ear (Image 2 is a closer crop: IGNORE its framing and zoom OUT so the head is smaller, with a clear margin of cream above the hair and beside the head, exactly like image 1), grey polo under an orange hi-vis vest with reflective strips.",
}


def gen2(who: str, n: int, style: str, ident: str | None) -> None:
    refs = [Image.open(style).convert("RGB").resize((1024, 1024))]
    txt = "Image 1 is the STYLE and FRAMING master: match its rendering, head size, eye height, lighting and background exactly, but it is a different person. "
    if ident:
        refs.append(Image.open(ident).convert("RGB"))
        txt += "Image 2 is the IDENTITY reference for the person to depict. "
    for i in range(1, n + 1):
        out = AV / "candidates" / f"{who}-v4-{i}.png"
        for attempt in range(6):
            try:
                generate([*refs, FRAME + txt + CHAR[who]], out)
                break
            except Exception as e:
                print("retry", attempt, str(e)[:120])
                time.sleep(60)


CUTE = (
    "Cute 3D animated-film (Pixar-like) avatar: big expressive glossy eyes, rounded soft face, soft blush on cheeks, "
    "slightly chibi-ish but with a visible neck and shoulders, soft studio lighting, plain solid cream #f6f3ec "
    "background, no text. Framing: head and upper chest only, front-facing, centred, eyes at about 38% from top, "
    "head height about 45% of frame, shoulders cut off by the bottom edge, no hands visible, gentle closed-lip smile. "
)
CUTE_CHAR = {
    "compass": "Depict EXACTLY the woman in image 1 (Meera): same face, big brown eyes, round rose glasses, pearl earrings, shoulder-length straight black hair, black button shirt. Crop her to head and upper chest; no hand, tablet or waving arm visible.",
    "beacon": "Identity: the woman in image 2 (Beacon): same face, long black side braid over one shoulder, small red bindi, tiny gold studs, teal blazer over cream kurta-style top, no glasses.",
    "anchor": "Identity: the man in image 2 (Arjun): same face, wavy swept-up black hair, light stubble, black tee under an open cream overshirt.",
    "harbor": "Identity: the man in image 2 (Harbor): same face, short cropped black hair, neat moustache, thick eyebrows, pen behind his ear, grey polo under an orange hi-vis vest with reflective strips.",
}


def gen3(who, n, tag, refs, style_note):
    imgs = [Image.open(r).convert("RGB") for r in refs]
    for i in range(1, n + 1):
        out = AV / "candidates" / f"{who}-{tag}-{i}.png"
        for attempt in range(6):
            try:
                generate([*imgs, CUTE + style_note + CUTE_CHAR[who]], out)
                break
            except Exception as e:
                print("retry", attempt, str(e)[:100])
                time.sleep(60)


OPT = {
    "beacon": "Character: Beacon, a young friendly Indian woman ~30: soft, pretty, rounded heart-shaped face (not flat), big glossy brown eyes with long lashes, gentle blush, warm friendly smile, small red bindi, neat braid falling over one shoulder, tiny gold studs, teal blazer over a cream top. Small neat ears. Image 3 is only a rough identity guide: make her face softer and prettier.",
    "harbor": "Character: Harbor, a friendly young Indian logistics guy ~30: soft rounded face, big glossy brown eyes, gentle blush, warm friendly smile, short neat black hair, a small softly trimmed moustache (light, not harsh or thick), small ears (NOT oversized), pen tucked behind one ear, grey polo under an orange hi-vis vest with reflective strips. Image 3 is only a rough identity guide: make his face softer and more charming.",
}


def gen4(who, n, refs):
    imgs = [Image.open(r).convert("RGB") for r in refs]
    note = ("Images 1 and 2 are the approved STYLE and FRAMING references (different people): copy exactly their cute "
            "3D animated-film rendering, big glossy eyes, rounded soft faces, blush, lighting, head size, eye height, "
            "crop at bottom edge and plain cream #f6f3ec background. ")
    for i in range(1, n + 1):
        out = AV / "candidates" / f"{who}-opt-{i}.png"
        for attempt in range(8):
            try:
                generate([*imgs, CUTE + note + OPT[who]], out)
                break
            except Exception as e:
                print("retry", attempt, str(e)[:100])
                time.sleep(60)


def pick(who: str, i) -> None:
    im = Image.open(AV / "candidates" / (f"{who}-{i}.png" if str(i).isdigit() else f"{who}-{i}.png")).convert("RGB")
    s = min(im.size)
    im = im.crop(((im.width - s) // 2, (im.height - s) // 2, (im.width + s) // 2, (im.height + s) // 2))
    im.resize((512, 512), Image.LANCZOS).save(AV / f"{who}.webp", quality=88, method=6)


def sheet() -> None:
    w, pad, label = 360, 28, 78
    img = Image.new("RGB", (4 * w + 5 * pad, w + label + 2 * pad), (246, 243, 236))
    d = ImageDraw.Draw(img)
    try:
        font = "/System/Library/Fonts/Helvetica.ttc"
        big, small = ImageFont.truetype(font, 26), ImageFont.truetype(font, 18)
    except OSError:
        big = small = ImageFont.load_default()
    for k, (aid, name, role) in enumerate(TEAM):
        x = pad + k * (w + pad)
        img.paste(Image.open(AV / f"{aid}.webp").convert("RGB").resize((w, w), Image.LANCZOS), (x, pad))
        d.text((x + w // 2, pad + w + 14), name, fill=(20, 33, 61), font=big, anchor="mt")
        d.text((x + w // 2, pad + w + 48), role, fill=(91, 103, 133), font=small, anchor="mt")
    img.save(AV / "team.png", optimize=True)


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "gen":
        gen(sys.argv[2], int(sys.argv[3]))
    elif cmd == "gen2":  # gen2 who n style_path [identity_path]
        gen2(sys.argv[2], int(sys.argv[3]), sys.argv[4], sys.argv[5] if len(sys.argv) > 5 else None)
    elif cmd == "gen3":  # gen3 who n tag style_note ref1 [ref2]
        gen3(sys.argv[2], int(sys.argv[3]), sys.argv[4], sys.argv[6:], sys.argv[5])
    elif cmd == "gen4":  # gen4 who n ref1 ref2 ref3
        gen4(sys.argv[2], int(sys.argv[3]), sys.argv[4:])
    elif cmd == "pick":
        pick(sys.argv[2], sys.argv[3])
    else:
        sheet()
