"""Category packs: everything that is specific to one retail category lives in a pack module.

The platform (agents, tools, rules, console) is category-neutral. A pack supplies the category wording, the
subcategories, the SKU and customer attributes, the compliance documents needed to onboard a brand, the
demo data that seeds the app, and sample insight wording. Select one with CATEGORY_PACK (default pet_care).

To add a category: copy pet_care.py, change the values, keep the same keys (tests/test_packs.py checks parity).
"""

from __future__ import annotations

import importlib
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_PACK = "pet_care"


@dataclass(frozen=True)
class Pack:
    id: str
    name: str  # "Pet care": label in the console
    noun: str  # "pet care": lower-case, for sentences
    retailer: str  # "an Indian pet-care e-commerce retailer"
    customer_noun: str  # "pet parents"
    subcategories: dict[str, str]  # id -> label
    sku_attributes: tuple[str, ...]
    customer_attributes: dict[str, str]  # key -> label, used to cut customer segments
    compliance_docs: dict[str, list[str]]  # vendor/application category -> documents needed to onboard
    doc_labels: dict[str, str]
    ids: dict[str, str]  # demo roles -> counterparty / vendor ids (see pet_care.py)
    demo: dict[str, Any]  # seed rows: counterparties, vendors, purchase_orders, applications, metrics, benchmarks
    rel_text: dict[str, str]  # category-specific wording in the relationship seed (notes, promises, signals, insights)
    insight_examples: dict[str, str] = field(default_factory=dict)  # one sample line per insight tag
    supply: dict[str, Any] = field(default_factory=dict)  # replenishment + pricing demo data (SKUs, vendors, competitors); empty = not loaded
    growth_loaded: bool = True  # False: the pack has no growth dataset; Compass's growth tools say so instead of using another category's data

    def prompt_block(self) -> str:
        """Category paragraph added to every agent's system instruction."""
        subs = ", ".join(self.subcategories.values())
        cust = ", ".join(self.customer_attributes.values())
        docs = "; ".join(f"{k}: {', '.join(v)}" for k, v in self.compliance_docs.items())
        return (
            f"Category pack: {self.name}. You work for {self.retailer}. Subcategories: {subs}. "
            f"Customers are described by: {cust}. Documents needed to onboard a brand, by category: {docs}. "
            "Use this category's own wording; never assume another category."
        )

    def public(self) -> dict[str, Any]:
        """What the console needs (labels, defaults)."""
        return {
            "id": self.id, "name": self.name, "noun": self.noun, "customer_noun": self.customer_noun,
            "subcategories": self.subcategories, "sku_attributes": list(self.sku_attributes),
            "customer_attributes": self.customer_attributes, "compliance_docs": self.compliance_docs,
            "default_brand_cp": self.ids["default_brand_cp"], "default_driver_cp": self.ids["driver_cp"],
        }  # fmt: skip


def available() -> list[str]:
    return sorted(p.stem for p in Path(__file__).parent.glob("*.py") if p.stem != "__init__")


def pack_name() -> str:
    return os.environ.get("CATEGORY_PACK", "").strip().lower() or DEFAULT_PACK


def get_pack() -> Pack:
    """The active pack (CATEGORY_PACK env, read on every call so tests can switch it)."""
    name = pack_name()
    if not re.fullmatch(r"[a-z][a-z0-9_]*", name) or name not in available():
        raise ValueError(f"Unknown CATEGORY_PACK '{name}'. Available: {', '.join(available())}")
    return importlib.import_module(f"{__name__}.{name}").PACK
