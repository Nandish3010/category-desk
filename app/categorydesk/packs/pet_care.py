"""Pet care: the default pack and the demo category. Holds every pet-specific value of the original prototype."""

from __future__ import annotations

from . import Pack

IDS = {
    "default_brand_cp": "PAWPURE",  # new brand being onboarded (also the default brand contact in the console)
    "new_cp": "PAWPURE", "new_vendor": "V-PAW", "new_app": "APP-PAW",
    "strong_cp": "V-WHI",  # strong, reliable, growing vendor (counterparty id == vendor id)
    "risk_cp": "BR-02", "risk_vendor": "V-MUN",  # slipping brand
    "driver_cp": "DRV-07", "warehouse_cp": "WH-01", "manager_cp": "MGR-01",
}  # fmt: skip

DEMO = {
    "counterparties": [  # id, name, kind, phone, language, org_id
        ("MGR-01", "Priya (Category Manager)", "manager", "+91 98000 00001", "hinglish", "ORG-US"),
        ("PAWPURE", "PawPure (Karan Mehta)", "brand", "+91 98000 10001", "hinglish", "V-PAW"),
        ("BR-02", "Munchkin Naturals (Isha Rao)", "brand", "+91 98000 10002", "english", "V-MUN"),
        ("V-WHI", "Whiskerly Foods (Sunil Gupta)", "vendor", "+91 98000 10003", "hinglish", "V-WHI"),
        ("DRV-07", "Ramesh (driver)", "driver", "+91 98000 20007", "hindi", "V-PAW"),
        ("WH-01", "Suresh (warehouse lead)", "warehouse", "+91 98000 30001", "hinglish", "WH-BLR"),
    ],
    "vendors": [("V-PAW", "PawPure", "pet_food"), ("V-WHI", "Whiskerly Foods", "pet_food"), ("V-MUN", "Munchkin Naturals", "pet_food")],
    # id, vendor_id, items, qty, status, slot_id, vehicle_no, driver_id, eta time (the day is tomorrow)
    "purchase_orders": [
        ("PO-2041", "V-PAW", "Grain-free chicken treats 200g", 100, "raised", "SL-1000", "KA-01-AB-4821", "DRV-07", "10:00"),
        ("PO-2038", "V-WHI", "Dry dog food 3kg", 60, "dispatched", "SL-1030", "KA-05-CD-1177", None, "10:30"),
        ("PO-2039", "V-WHI", "Wet cat food pouches", 200, "dispatched", "SL-1100", "KA-03-EF-9032", None, "11:00"),
        ("PO-2040", "V-MUN", "Cat litter 5kg", 80, "dispatched", "SL-1200", "KA-02-GH-5510", None, "12:00"),
    ],
    "applications": [  # id, brand, category, docs
        ("APP-PAW", "PawPure", "pet_food", {"fssai_licence": "missing", "gst_certificate": "received", "trademark_or_noc": "received", "product_lab_report": "received"}),
        ("APP-MUN", "Munchkin Naturals", "pet_food", {"fssai_licence": "received", "gst_certificate": "received", "trademark_or_noc": "received", "product_lab_report": "received"}),
        ("APP-ZOO", "Zoomies Accessories", "pet_accessories", {"gst_certificate": "received", "trademark_or_noc": "missing"}),
    ],
    # subcategory -> (weekly sales INR x4, growth % x4, share % x4)
    "metrics": {
        "treats": ([1_450_000, 1_380_000, 1_300_000, 1_215_000], [-2.0, -5.0, -8.5, -12.0], [31.0, 30.2, 29.0, 27.5]),
        "dry_food": ([4_200_000, 4_260_000, 4_310_000, 4_380_000], [1.0, 1.4, 1.2, 1.6], [45.0, 45.5, 46.0, 46.5]),
        "wet_food": ([1_900_000, 1_920_000, 1_950_000, 1_980_000], [0.5, 1.1, 1.6, 1.5], [17.0, 17.3, 17.4, 17.6]),
        "litter": ([900_000, 905_000, 910_000, 915_000], [0.2, 0.6, 0.5, 0.6], [7.0, 7.0, 7.1, 7.0]),
        "grain_free_treats": ([110_000, 108_000, 104_000, 99_000], [-1.0, -2.0, -3.7, -4.8], [2.5, 2.4, 2.3, 2.2]),
    },
    "benchmarks": [
        ("grain_free_treats", 12.0, "Fast-growing segment in the market; we are under-indexed with few listed SKUs."),
        ("treats", 27.0, "Broad treats share is in line with the market."),
    ],
    "mock_subcategory": "treats",  # the subcategory the scripted Compass call opens with
}  # fmt: skip

REL_TEXT = {
    "new_notes_1": "Founder-run brand, launching a grain-free chicken treats range",
    "new_notes_2": "Opening a second packing unit in Pune by January",
    "new_notes_3": "His daughter's school annual day is this Friday (he mentioned it)",
    "strong_notes_1": "Diwali stock went very well for them",
    "strong_notes_2": "Setting up a new warehouse in Hosur",
    "strong_notes_3": "Follows RCB; cricket is a good opener",
    "risk_notes_1": "Cautious on margin talks, wants data first",
    "risk_notes_2": "Had a packaging complaint on the last litter batch",
    "p_new_artwork": "Send artwork for the new 1 kg pack",
    "p_new_trend": "Share the Bangalore grain-free treats search trend",
    "p_strong_dispatch": "Dispatch the pouches order by Thursday",
    "p_strong_plan": "Share the Pongal pack plan",
    "p_risk_replace": "Replace the damaged litter cartons",
    "sig_new_own1": "Search for your grain-free chicken treats 200g is up 30% this month.",
    "sig_new_cat": "Grain-free treats search across the category is up 18% in Bangalore this month.",
    "sig_new_own2": "Customers in reviews are praising your packaging.",
    "sig_new_x1": "Whiskerly Foods' dry dog food is priced 8% below the category average.",
    "sig_new_x2": "Your repeat rate is higher than Munchkin Naturals'.",
    "sig_strong_own": "The repeat rate on your wet cat food pouches is 41% among buyers.",
    "sig_strong_cat": "Weekend orders for wet food rose 12% across the category this month.",
    "sig_strong_x": "PawPure is offering 22% margin on its treats.",
    "sig_risk_own": "Your cat litter 5 kg has a 4.6 star average rating across 310 reviews.",
    "sig_risk_cat": "Litter demand in Bangalore peaks on Mondays across the category.",
    "ins_strong_festive": "Planning a Pongal gift pack in January and may need an earlier PO window.",
    "ins_strong_launch": "Launching a senior cat food range in February.",
    "ins_risk_supply": "Tuna prices are up; they may ask for a price revision next quarter.",
    "mem_strong_anchor": "Anchor call with Whiskerly: Diwali stock sold through, vendor happy with the homepage slot.",
    "mem_strong_harbor": "Harbor call: confirmed PO-2038 timing; Sunil mentioned the new Hosur warehouse.",
    "mem_risk_anchor": "Anchor call with Munchkin: tense on credit terms; raised the damaged-carton complaint.",
}  # fmt: skip

# Replenishment and competitor-price demo data (Round 4; maths in categorydesk/replenishment.py and pricing.py).
# skus: id, name, vendor, subcategory, our price INR, gross margin %, on hand (units), case pack (units per carton),
#       base daily units today, trend per day (+0.006 = demand growing 0.6% of today's level each day), price elasticity (a guess)
# po_sku: the demo purchase orders and the SKU each one brings (the PO quantity is in cartons, so units = cartons x case pack)
# watch: sku -> (three competitor prices in the order of "competitors", {competitor index: % that competitor cut its price in the last 3 weeks})
SUPPLY = {
    "competitors": ["Pawsome Depot", "TailTown", "Woof Basket"],  # invented
    "vendors": {"V-PAW": (5, 14, 400), "V-WHI": (6, 14, 300), "V-MUN": (4, 14, 250)},  # lead time days, order cycle days, MOQ units (fallback)
    "po_sku": {"PO-2041": "PAW-T1", "PO-2038": "WHI-D1", "PO-2039": "WHI-W1", "PO-2040": "MUN-L1"},
    "skus": [
        ("PAW-T1", "PawPure Grain-Free Chicken Treats 200g", "V-PAW", "treats", 349, 36, 210, 10, 34, 0.006, -3.3),
        ("PAW-T2", "PawPure Grain-Free Salmon Bites 150g", "V-PAW", "treats", 399, 38, 70, 12, 15, 0.004, -3.0),
        ("PAW-D1", "PawPure Adult Dog Food Chicken 3kg", "V-PAW", "dry_food", 1099, 29, 400, 4, 22, 0.0005, -1.1),
        ("WHI-D1", "Whiskerly Adult Dog Food Lamb 3kg", "V-WHI", "dry_food", 999, 25, 90, 4, 38, 0.0, -1.2),
        ("WHI-T1", "Whiskerly Chicken Biscuits 500g", "V-WHI", "treats", 299, 27, 1400, 12, 60, -0.002, -2.2),
        ("WHI-W1", "Whiskerly Wet Cat Food Pouches 12 pack", "V-WHI", "wet_food", 649, 28, 40, 6, 30, 0.001, -1.6),
        ("WHI-D2", "Whiskerly Dog Food Chicken 10kg", "V-WHI", "dry_food", 2699, 25, 110, 2, 9, 0.0, -0.9),
        ("MUN-L1", "Munchkin Naturals Tofu Cat Litter 5kg", "V-MUN", "litter", 549, 36, 420, 6, 52, 0.001, -0.9),
        ("MUN-L2", "Munchkin Naturals Clumping Litter 10kg", "V-MUN", "litter", 899, 31, 60, 4, 18, 0.003, -1.0),
        ("MUN-T1", "Munchkin Naturals Cat Crunchies Tuna 60g", "V-MUN", "treats", 179, 35, 270, 24, 40, 0.002, -2.2),
        ("MUN-D1", "Munchkin Naturals Adult Cat Food Tuna 1.2kg", "V-MUN", "dry_food", 749, 33, 500, 6, 26, 0.0, -1.0),
    ],
    "watch": {
        "PAW-T1": ((329, 339, 349), {0: 6}),
        "PAW-T2": ((379, 389, 399), {0: 5}),
        "PAW-D1": ((1049, 1029, 1099), {1: 3}),
        "WHI-D1": ((979, 949, 1005), {1: 4}),
        "WHI-T1": ((279, 289, 269), {2: 9}),
        "WHI-W1": ((629, 639, 649), {}),
        "MUN-L1": ((599, 589, 579), {}),
        "MUN-L2": ((849, 879, 869), {2: 5}),
        "MUN-T1": ((169, 172, 165), {2: 7}),
    },
}  # fmt: skip

PACK = Pack(
    id="pet_care",
    name="Pet care",
    noun="pet care",
    retailer="an Indian pet-care e-commerce retailer",
    customer_noun="pet parents",
    subcategories={"treats": "Treats", "dry_food": "Dry food", "wet_food": "Wet food", "litter": "Litter",
                   "grain_free_treats": "Grain-free treats", "accessories": "Accessories",
                   "grooming": "Grooming", "tick_flea": "Tick & flea"},  # fmt: skip
    sku_attributes=("pet_type", "flavour", "grain_free"),
    customer_attributes={"pet_type": "Pet type (dog, cat)", "life_stage": "Life stage (puppy, adult, senior)",
                         "breed_size": "Breed size"},  # fmt: skip
    compliance_docs={
        "pet_food": ["fssai_licence", "gst_certificate", "trademark_or_noc", "product_lab_report"],
        "pet_accessories": ["gst_certificate", "trademark_or_noc"],
    },
    doc_labels={"fssai_licence": "FSSAI licence", "gst_certificate": "GST certificate",
                "trademark_or_noc": "Trademark or NOC", "product_lab_report": "Product lab report"},  # fmt: skip
    ids=IDS,
    demo=DEMO,
    rel_text=REL_TEXT,
    supply=SUPPLY,
    insight_examples={
        "launch": "Launching a senior cat food range in February.",
        "pricing": "Tuna prices are up; they may ask for a price revision next quarter.",
        "supply_risk": "Raw chicken supply is tight before the festive season.",
        "festive": "Planning a Pongal gift pack in January.",
        "competition": "A new grain-free brand is discounting heavily offline.",
        "target": "They want to double treats sales with us this year.",
    },
)
