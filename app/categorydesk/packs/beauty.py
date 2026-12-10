"""Personal care and beauty: a second small pack that proves the platform is not pet-only.

Same ids for the structural roles (manager, driver, warehouse), different brands, products, documents and
customer attributes. Compliance documents are indicative demo values (CDSCO cosmetics registration, BIS where a
standard applies), not legal advice.
"""

from __future__ import annotations

from . import Pack

IDS = {
    "default_brand_cp": "GLOWLEAF",
    "new_cp": "GLOWLEAF", "new_vendor": "V-GLO", "new_app": "APP-GLO",
    "strong_cp": "V-VEL",
    "risk_cp": "BR-02", "risk_vendor": "V-DER",
    "driver_cp": "DRV-07", "warehouse_cp": "WH-01", "manager_cp": "MGR-01",
}  # fmt: skip

DEMO = {
    "counterparties": [
        ("MGR-01", "Priya (Category Manager)", "manager", "+91 98000 00001", "hinglish", "ORG-US"),
        ("GLOWLEAF", "Glowleaf Botanics (Ananya Bose)", "brand", "+91 98000 10001", "hinglish", "V-GLO"),
        ("BR-02", "Dermavie Labs (Isha Rao)", "brand", "+91 98000 10002", "english", "V-DER"),
        ("V-VEL", "Velvet Roots (Sunil Gupta)", "vendor", "+91 98000 10003", "hinglish", "V-VEL"),
        ("DRV-07", "Ramesh (driver)", "driver", "+91 98000 20007", "hindi", "V-GLO"),
        ("WH-01", "Suresh (warehouse lead)", "warehouse", "+91 98000 30001", "hinglish", "WH-BLR"),
    ],
    "vendors": [("V-GLO", "Glowleaf Botanics", "skincare"), ("V-VEL", "Velvet Roots", "haircare"), ("V-DER", "Dermavie Labs", "skincare")],
    "purchase_orders": [
        ("PO-2041", "V-GLO", "Vitamin C face serum 30ml", 100, "raised", "SL-1000", "KA-01-AB-4821", "DRV-07", "10:00"),
        ("PO-2038", "V-VEL", "Onion hair oil 200ml", 60, "dispatched", "SL-1030", "KA-05-CD-1177", None, "10:30"),
        ("PO-2039", "V-VEL", "Argan shampoo 340ml", 200, "dispatched", "SL-1100", "KA-03-EF-9032", None, "11:00"),
        ("PO-2040", "V-DER", "SPF 50 sunscreen gel 50g", 80, "dispatched", "SL-1200", "KA-02-GH-5510", None, "12:00"),
    ],
    "applications": [
        ("APP-GLO", "Glowleaf Botanics", "skincare", {"cdsco_cosmetics_registration": "missing", "gst_certificate": "received", "trademark_or_noc": "received", "product_safety_report": "received"}),
        ("APP-DER", "Dermavie Labs", "skincare", {"cdsco_cosmetics_registration": "received", "gst_certificate": "received", "trademark_or_noc": "received", "product_safety_report": "received"}),
        ("APP-HUE", "Hue Studio", "makeup", {"gst_certificate": "received", "trademark_or_noc": "missing", "cdsco_cosmetics_registration": "received", "bis_certificate": "missing", "product_safety_report": "received"}),
    ],
    "metrics": {
        "skincare": ([2_600_000, 2_650_000, 2_720_000, 2_800_000], [1.0, 1.9, 2.6, 2.9], [34.0, 34.2, 34.6, 35.0]),
        "haircare": ([2_100_000, 2_080_000, 2_090_000, 2_110_000], [0.2, -0.9, 0.5, 1.0], [27.0, 26.8, 26.7, 26.6]),
        "makeup": ([1_500_000, 1_470_000, 1_420_000, 1_350_000], [-1.0, -2.0, -3.4, -4.9], [19.0, 18.5, 17.9, 17.0]),
        "sunscreen": ([700_000, 760_000, 830_000, 910_000], [6.0, 8.6, 9.2, 9.6], [9.0, 9.5, 10.1, 10.8]),
        "clean_skincare": ([120_000, 118_000, 114_000, 109_000], [-1.0, -1.7, -3.4, -4.4], [2.6, 2.5, 2.4, 2.3]),
    },
    "benchmarks": [
        ("clean_skincare", 11.0, "Fast-growing segment in the market; we are under-indexed with few listed SKUs."),
        ("makeup", 21.0, "Makeup share is slipping against the market."),
    ],
    "mock_subcategory": "skincare",
}  # fmt: skip

REL_TEXT = {
    "new_notes_1": "Founder-run brand, launching a clean vitamin C serum range",
    "new_notes_2": "Opening a second filling unit in Baddi by January",
    "new_notes_3": "Her sister's wedding is this Friday (she mentioned it)",
    "strong_notes_1": "Wedding-season stock went very well for them",
    "strong_notes_2": "Setting up a new warehouse in Hosur",
    "strong_notes_3": "Follows RCB; cricket is a good opener",
    "risk_notes_1": "Cautious on margin talks, wants data first",
    "risk_notes_2": "Had a leaking-pump complaint on the last sunscreen batch",
    "p_new_artwork": "Send artwork for the new 50 ml pack",
    "p_new_trend": "Share the Bangalore vitamin C serum search trend",
    "p_strong_dispatch": "Dispatch the shampoo order by Thursday",
    "p_strong_plan": "Share the Pongal gift pack plan",
    "p_risk_replace": "Replace the leaking sunscreen tubes",
    "sig_new_own1": "Search for your vitamin C serum 30 ml is up 30% this month.",
    "sig_new_cat": "Clean skincare search across the category is up 18% in Bangalore this month.",
    "sig_new_own2": "Customers in reviews are praising your packaging.",
    "sig_new_x1": "Velvet Roots' hair oil is priced 8% below the category average.",
    "sig_new_x2": "Your repeat rate is higher than Dermavie Labs'.",
    "sig_strong_own": "The repeat rate on your argan shampoo is 41% among buyers.",
    "sig_strong_cat": "Weekend orders for haircare rose 12% across the category this month.",
    "sig_strong_x": "Glowleaf Botanics is offering 22% margin on its serums.",
    "sig_risk_own": "Your SPF 50 sunscreen gel has a 4.6 star average rating across 310 reviews.",
    "sig_risk_cat": "Sunscreen demand in Bangalore peaks on Mondays across the category.",
    "ins_strong_festive": "Planning a Pongal gift pack in January and may need an earlier PO window.",
    "ins_strong_launch": "Launching a bond-repair hair mask range in February.",
    "ins_risk_supply": "Zinc oxide prices are up; they may ask for a price revision next quarter.",
    "mem_strong_anchor": "Anchor call with Velvet Roots: wedding-season stock sold through, vendor happy with the homepage slot.",
    "mem_strong_harbor": "Harbor call: confirmed PO-2038 timing; Sunil mentioned the new Hosur warehouse.",
    "mem_risk_anchor": "Anchor call with Dermavie: tense on credit terms; raised the leaking-tube complaint.",
}  # fmt: skip

# Replenishment and competitor-price demo data (same shape as pet_care.SUPPLY; a small set, enough to run both features).
SUPPLY = {
    "competitors": ["Glow Bazaar", "Bloomhaus", "Velvet Aisle"],  # invented
    "vendors": {"V-GLO": (7, 14, 300), "V-VEL": (5, 14, 300), "V-DER": (6, 14, 250)},
    "po_sku": {"PO-2041": "GLO-S1", "PO-2038": "VEL-H1", "PO-2039": "VEL-H2", "PO-2040": "DER-S1"},
    "skus": [
        ("GLO-S1", "Glowleaf Vitamin C Face Serum 30ml", "V-GLO", "skincare", 799, 42, 150, 6, 18, 0.005, -2.4),
        ("GLO-S2", "Glowleaf Gentle Foaming Cleanser 100ml", "V-GLO", "skincare", 299, 38, 600, 24, 30, 0.0, -1.8),
        ("VEL-H1", "Velvet Roots Onion Hair Oil 200ml", "V-VEL", "haircare", 349, 30, 80, 12, 28, 0.002, -2.0),
        ("VEL-H2", "Velvet Roots Argan Shampoo 340ml", "V-VEL", "haircare", 449, 31, 90, 4, 22, 0.0, -1.5),
        ("VEL-H3", "Velvet Roots Hair Mask 250g", "V-VEL", "haircare", 549, 33, 70, 6, 12, 0.004, -1.4),
        ("DER-S1", "Dermavie SPF 50 Sunscreen Gel 50g", "V-DER", "sunscreen", 499, 38, 60, 12, 24, 0.006, -1.3),
        ("DER-S2", "Dermavie Niacinamide Serum 30ml", "V-DER", "skincare", 599, 40, 50, 12, 20, 0.003, -2.0),
    ],
    "watch": {
        "GLO-S1": ((749, 759, 799), {0: 6}),
        "VEL-H1": ((319, 329, 345), {0: 8}),
        "VEL-H3": ((529, 539, 549), {}),
        "DER-S1": ((549, 539, 559), {}),
        "DER-S2": ((569, 579, 599), {1: 4}),
    },
}  # fmt: skip

PACK = Pack(
    id="beauty",
    name="Personal care and beauty",
    noun="personal care and beauty",
    retailer="an Indian beauty and personal-care e-commerce retailer",
    customer_noun="beauty shoppers",
    subcategories={"skincare": "Skincare", "haircare": "Haircare", "makeup": "Makeup", "sunscreen": "Sunscreen",
                   "clean_skincare": "Clean skincare"},  # fmt: skip
    sku_attributes=("skin_type", "concern", "spf", "fragrance_free"),
    customer_attributes={"skin_type": "Skin type (oily, dry, combination, sensitive)",
                         "concern": "Main concern (acne, pigmentation, hair fall, ageing)",
                         "routine_stage": "Routine stage (starter, regular, advanced)"},  # fmt: skip
    compliance_docs={
        "skincare": ["cdsco_cosmetics_registration", "gst_certificate", "trademark_or_noc", "product_safety_report"],
        "haircare": ["cdsco_cosmetics_registration", "gst_certificate", "trademark_or_noc", "bis_certificate"],
        "makeup": ["cdsco_cosmetics_registration", "gst_certificate", "trademark_or_noc", "bis_certificate", "product_safety_report"],
    },
    doc_labels={"cdsco_cosmetics_registration": "CDSCO cosmetics registration", "bis_certificate": "BIS certificate (where a standard applies)",
                "gst_certificate": "GST certificate", "trademark_or_noc": "Trademark or NOC", "product_safety_report": "Product safety report"},  # fmt: skip
    ids=IDS,
    demo=DEMO,
    rel_text=REL_TEXT,
    supply=SUPPLY,
    growth_loaded=False,  # no beauty growth dataset yet (brands, SKUs, assets, customer segments); see tests/test_packs.py
    insight_examples={
        "launch": "Launching a bond-repair hair mask range in February.",
        "pricing": "Zinc oxide prices are up; they may ask for a price revision next quarter.",
        "supply_risk": "Glass-bottle supply is tight before the wedding season.",
        "festive": "Planning a Pongal gift pack in January.",
        "competition": "A new clean-beauty brand is discounting heavily on marketplaces.",
        "target": "They want to double serum sales with us this year.",
    },
)
