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

PACK = Pack(
    id="pet_care",
    name="Pet care",
    noun="pet care",
    retailer="an Indian pet-care e-commerce retailer",
    customer_noun="pet parents",
    subcategories={"treats": "Treats", "dry_food": "Dry food", "wet_food": "Wet food", "litter": "Litter",
                   "grain_free_treats": "Grain-free treats", "accessories": "Accessories"},  # fmt: skip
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
    insight_examples={
        "launch": "Launching a senior cat food range in February.",
        "pricing": "Tuna prices are up; they may ask for a price revision next quarter.",
        "supply_risk": "Raw chicken supply is tight before the festive season.",
        "festive": "Planning a Pongal gift pack in January.",
        "competition": "A new grain-free brand is discounting heavily offline.",
        "target": "They want to double treats sales with us this year.",
    },
)
