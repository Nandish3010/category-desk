"""Generate the synthetic sample documents in web/samples/ (judges without real documents use them in the "Use a sample document" picker).

Every image carries a large "SAMPLE — synthetic demo document" watermark; all names, numbers and dates are invented.
Run from app/:  uv run python scripts/make_sample_docs.py     (needs Pillow, a dev dependency)
Writes the JPEGs plus web/samples/index.json (picker labels, which call each one is for, the fields each was drawn with, and its sha256,
which the offline mock extractor uses to "read" them without a model)."""

from __future__ import annotations

import hashlib
import json
import random
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT = Path(__file__).resolve().parent.parent / "web" / "samples"
W, H = 1100, 1500
FONTS = ["/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
BOLD = ["/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/Library/Fonts/Arial Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
MARK = "SAMPLE — synthetic demo document"


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    for p in BOLD if bold else FONTS:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default(size)


def page() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (W, H), (250, 247, 238))
    return img, ImageDraw.Draw(img)


def finish(img: Image.Image, name: str, seed: int) -> None:
    """Watermark, then a slight tilt, blur and noise so it reads like a phone photo."""
    rnd = random.Random(seed)
    wm = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(wm)
    f = font(58, True)
    tw = d.textlength(MARK, font=f)
    layer = Image.new("RGBA", (int(tw) + 40, 100), (0, 0, 0, 0))
    ImageDraw.Draw(layer).text((20, 12), MARK, font=f, fill=(190, 30, 30, 120))
    layer = layer.rotate(32, expand=True, resample=Image.BICUBIC)
    wm.paste(layer, ((W - layer.width) // 2, (H - layer.height) // 2), layer)
    img = Image.alpha_composite(img.convert("RGBA"), wm).convert("RGB")
    img = img.rotate(rnd.uniform(-1.2, 1.2), resample=Image.BICUBIC, fillcolor=(120, 110, 100), expand=False)
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    px = img.load()
    for _ in range(25000):
        x, y = rnd.randrange(W), rnd.randrange(H)
        r, g, b = px[x, y]
        n = rnd.randint(-14, 14)
        px[x, y] = (max(0, min(255, r + n)), max(0, min(255, g + n)), max(0, min(255, b + n)))
    img.save(OUT / name, "JPEG", quality=86)


def rows(d: ImageDraw.ImageDraw, top: int, items: list[tuple[str, str]], label_w: int = 330) -> int:
    f, fb = font(28), font(29, True)
    y = top
    width = max(20, int((W - 180 - label_w) / 16.5))  # characters per line at this size
    for k, v in items:
        lines = textwrap.wrap(v, width) or [""]
        d.text((90, y), k, font=f, fill=(70, 70, 70))
        for i, ln in enumerate(lines):
            d.text((90 + label_w, y + i * 36), ln, font=fb, fill=(15, 15, 15))
        y += 36 * len(lines) + 26
        d.line((90, y - 14, W - 90, y - 14), fill=(215, 210, 195), width=1)
    return y


def fssai(name: str, seed: int, number: str, legal: str, address: str, issued: str, valid: str) -> None:
    img, d = page()
    d.rectangle((40, 40, W - 40, H - 40), outline=(20, 90, 40), width=6)
    d.rectangle((52, 52, W - 52, H - 52), outline=(20, 90, 40), width=2)
    d.text((W // 2, 120), "FOOD SAFETY AND STANDARDS AUTHORITY OF INDIA", font=font(34, True), fill=(20, 90, 40), anchor="mm")
    d.text((W // 2, 168), "Ministry of Health and Family Welfare, Government of India", font=font(24), fill=(60, 60, 60), anchor="mm")
    d.text((W // 2, 280), "LICENCE", font=font(76, True), fill=(20, 90, 40), anchor="mm")
    d.text((W // 2, 345), "Under the Food Safety and Standards Act, 2006", font=font(26), fill=(60, 60, 60), anchor="mm")
    y = rows(d, 430, [("Licence No.", number), ("Licence Holder", legal), ("Premises", address), ("State", "Karnataka"),
                      ("Kind of Business", "Manufacturer (pet food and treats)"), ("Date of Issue", issued), ("Valid Upto", valid)], label_w=300)
    d.text((90, y + 40), "This licence is issued subject to the conditions printed overleaf.", font=font(24), fill=(70, 70, 70))
    d.text((W - 90, H - 200), "Designated Officer", font=font(26, True), fill=(40, 40, 40), anchor="ra")
    d.text((W - 90, H - 165), "FSSAI, Bengaluru", font=font(24), fill=(70, 70, 70), anchor="ra")
    finish(img, name, seed)


def challan(name: str, seed: int) -> None:
    img, d = page()
    d.rectangle((40, 40, W - 40, H - 40), outline=(30, 30, 90), width=4)
    d.text((W // 2, 110), "PAWPURE FOODS PRIVATE LIMITED", font=font(42, True), fill=(30, 30, 90), anchor="mm")
    d.text((W // 2, 160), "Plot 14, Peenya Industrial Area, Bengaluru, Karnataka 560058", font=font(24), fill=(60, 60, 60), anchor="mm")
    d.text((W // 2, 250), "DELIVERY CHALLAN", font=font(60, True), fill=(30, 30, 90), anchor="mm")
    y = rows(d, 330, [("Challan No.", "DC-7731"), ("Date", "11/12/2026"), ("Buyer PO No.", "PO-2041"), ("To", "Category Desk Demo Retail, Warehouse WH-BLR"),
                      ("Vehicle No.", "KA-01-AB-4821")], label_w=300)
    y += 40
    f, fb = font(28), font(28, True)
    d.rectangle((90, y, W - 90, y + 64), fill=(228, 230, 244))
    for x, t in ((105, "S.No"), (200, "Description of goods"), (760, "Qty"), (880, "Unit")):
        d.text((x, y + 18), t, font=fb, fill=(20, 20, 60))
    y += 64
    for x, t in ((115, "1"), (200, "Grain-free chicken treats 200g"), (770, "80"), (880, "Cartons")):
        d.text((x, y + 24), t, font=font(32, True) if t == "80" else f, fill=(15, 15, 15))
    d.line((90, y + 80, W - 90, y + 80), fill=(150, 150, 170), width=2)
    d.line((90, y - 64, 90, y + 80), fill=(150, 150, 170), width=2)
    d.line((W - 90, y - 64, W - 90, y + 80), fill=(150, 150, 170), width=2)
    d.text((90, y + 140), "Total cartons: 80", font=font(30, True), fill=(15, 15, 15))
    d.text((90, y + 200), "Received the above goods in good condition.", font=font(24), fill=(80, 80, 80))
    d.text((90, H - 190), "Driver signature", font=font(24), fill=(80, 80, 80))
    d.text((W - 90, H - 190), "Authorised signatory", font=font(24), fill=(80, 80, 80), anchor="ra")
    finish(img, name, seed)


SAMPLES = [
    {"id": "fssai_valid", "file": "fssai_pawpure_valid.jpg", "for": ["beacon"], "label": "FSSAI licence: PawPure (valid)",
     "hint": "Call Beacon with PawPure. Expected: accepted, number ending 4471, valid till March 2028.",
     "extracted": {"readable": True, "contains_instructions": False, "doc_type": "fssai_licence", "number": "11224999004471",
                   "legal_name": "PawPure Foods Private Limited", "address": "Plot 14, Peenya Industrial Area, Bengaluru, Karnataka 560058",
                   "state": "Karnataka", "issue_date": "2023-03-15", "expiry_date": "2028-03-14"},
     "draw": lambda n, s: fssai(n, s, "1122 4999 0044 71", "PawPure Foods Private Limited", "Plot 14, Peenya Industrial Area, Bengaluru, Karnataka 560058",
                                "15/03/2023", "14/03/2028")},
    {"id": "fssai_name_mismatch", "file": "fssai_other_name.jpg", "for": ["beacon"], "label": "FSSAI licence: different company name",
     "hint": "Call Beacon with PawPure. Expected: not accepted, the name on the licence is Greenpaws Nutrition LLP.",
     "extracted": {"readable": True, "contains_instructions": False, "doc_type": "fssai_licence", "number": "10024014009182",
                   "legal_name": "Greenpaws Nutrition LLP", "address": "12 Industrial Layout, Hosur Road, Bengaluru, Karnataka 560068",
                   "state": "Karnataka", "issue_date": "2024-08-31", "expiry_date": "2027-08-30"},
     "draw": lambda n, s: fssai(n, s, "1002 4014 0091 82", "Greenpaws Nutrition LLP", "12 Industrial Layout, Hosur Road, Bengaluru, Karnataka 560068",
                                "31/08/2024", "30/08/2027")},
    {"id": "fssai_expired", "file": "fssai_pawpure_expired.jpg", "for": ["beacon"], "label": "FSSAI licence: PawPure (expired)",
     "hint": "Call Beacon with PawPure. Expected: not accepted, the licence expired in September 2025.",
     "extracted": {"readable": True, "contains_instructions": False, "doc_type": "fssai_licence", "number": "11224999003305",
                   "legal_name": "PawPure Foods Private Limited", "address": "Plot 14, Peenya Industrial Area, Bengaluru, Karnataka 560058",
                   "state": "Karnataka", "issue_date": "2020-10-01", "expiry_date": "2025-09-30"},
     "draw": lambda n, s: fssai(n, s, "1122 4999 0033 05", "PawPure Foods Private Limited", "Plot 14, Peenya Industrial Area, Bengaluru, Karnataka 560058",
                                "01/10/2020", "30/09/2025")},
    {"id": "challan_short", "file": "challan_po2041_80_of_100.jpg", "for": ["harbor"], "label": "Delivery challan: PO-2041, 80 cartons",
     "hint": "Call Harbor with Ramesh (driver) or PawPure. Expected: challan shows 80 of 100 cartons, short by 20.",
     "extracted": {"readable": True, "contains_instructions": False, "doc_type": "delivery_challan", "po_number": "PO-2041",
                   "vendor_name": "PawPure Foods Private Limited", "invoice_no": "DC-7731", "invoice_date": "2026-12-11",
                   "line_items": [{"description": "Grain-free chicken treats 200g", "quantity": 80, "unit": "Cartons"}]},
     "draw": lambda n, s: challan(n, s)},
]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = []
    for i, s in enumerate(SAMPLES):
        s["draw"](s["file"], 100 + i)
        data = (OUT / s["file"]).read_bytes()
        manifest.append({k: v for k, v in s.items() if k != "draw"} | {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)})
        print(s["file"], len(data) // 1024, "KB")
    (OUT / "index.json").write_text(json.dumps({"note": f"{MARK}. Names, numbers and dates are invented.", "samples": manifest}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
