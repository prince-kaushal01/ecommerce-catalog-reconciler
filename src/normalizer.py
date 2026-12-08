"""Product name, synonym, and unit/pack-size normalization utilities."""

from __future__ import annotations

import re
from typing import Any, Optional

# Common catalog suffixes/descriptors to strip after removing parentheticals
_CATALOG_SUFFIX_PATTERNS = [
    r"\b(?:naturally\s+grown|naturally\s+ripen(?:ed)?)\b",
    r"\b(?:natural|organic|fresh|farm\s+fresh)\b",
]

# Trailing pack/unit tokens in product names like "Cauliflower, 1 pc" or "Tomato 500gm"
_TRAILING_PACK_RE = re.compile(
    r"(?:,|\s)+\d+(?:\.\d+)?\s*(?:kg|kgs|gm|gms|g|gram|grams|ml|ltr|ltrs|l|pc|pcs|piece|pieces|bundle|bundles|punnet)\b\.?$",
    re.IGNORECASE,
)

_PAREN_RE = re.compile(r"\([^)]*\)")
_PUNCT_RE = re.compile(r"[^\w\s]", re.UNICODE)
_WHITESPACE_RE = re.compile(r"\s+")

# Unit canonicalization map: unit_string -> (canonical_unit, multiplier_to_canonical)
UNIT_CONVERSIONS: dict[str, tuple[str, float]] = {
    "kg": ("gm", 1000.0),
    "kgs": ("gm", 1000.0),
    "kilogram": ("gm", 1000.0),
    "kilograms": ("gm", 1000.0),
    "g": ("gm", 1.0),
    "gm": ("gm", 1.0),
    "gms": ("gm", 1.0),
    "gram": ("gm", 1.0),
    "grams": ("gm", 1.0),
    "l": ("ml", 1000.0),
    "ltr": ("ml", 1000.0),
    "ltrs": ("ml", 1000.0),
    "liter": ("ml", 1000.0),
    "liters": ("ml", 1000.0),
    "litre": ("ml", 1000.0),
    "litres": ("ml", 1000.0),
    "ml": ("ml", 1.0),
    "pc": ("piece", 1.0),
    "pcs": ("piece", 1.0),
    "piece": ("piece", 1.0),
    "pieces": ("piece", 1.0),
    "unit": ("piece", 1.0),
    "units": ("piece", 1.0),
    "no": ("piece", 1.0),
    "nos": ("piece", 1.0),
    "bundle": ("bundle", 1.0),
    "bundles": ("bundle", 1.0),
    "bunch": ("bundle", 1.0),
    "bunches": ("bundle", 1.0),
    "punnet": ("punnet", 1.0),
    "punnets": ("punnet", 1.0),
}

_COMBINED_UNIT_RE = re.compile(
    r"^\s*(\d+(?:\.\d+)?)\s*([a-zA-Z]+)\s*$"
)
_RANGE_PACK_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*[-–to]+\s*(\d+(?:\.\d+)?)\s*([a-zA-Z]+)",
    re.IGNORECASE,
)
_SINGLE_PACK_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*([a-zA-Z]+)",
    re.IGNORECASE,
)

# Common Hindi pack-size phrases seen in catalog child_product_name
_HINDI_PACK_MAP: list[tuple[str, tuple[float, str]]] = [
    ("सवा लीटर", (1250.0, "ml")),
    ("पौने लीटर", (750.0, "ml")),
    ("आधा लीटर", (500.0, "ml")),
    ("एक लीटर", (1000.0, "ml")),
    ("आधा किलो", (500.0, "gm")),
    ("एक किलो", (1000.0, "gm")),
    ("ढाई सौ ग्राम", (250.0, "gm")),
    ("ढाई सौ", (250.0, "gm")),
    ("सौ ग्राम", (100.0, "gm")),
]


def normalize_product_name(name: Optional[str]) -> str:
    """Normalize a single product name or synonym segment for matching.

    Steps:
    1. Strip parentheticals (e.g., Hindi translations or promo notes).
    2. Strip trailing inline pack/unit specifications (e.g., ', 1 pc').
    3. Lowercase and remove common catalog suffixes ('- Natural', '- Organic').
    4. Remove punctuation and collapse whitespace.
    """
    if not name:
        return ""

    text = str(name)
    text = _PAREN_RE.sub(" ", text)
    text = _TRAILING_PACK_RE.sub("", text)
    text = text.lower()

    for pattern in _CATALOG_SUFFIX_PATTERNS:
        text = re.sub(pattern, " ", text, flags=re.IGNORECASE)

    text = _PUNCT_RE.sub(" ", text)
    text = _WHITESPACE_RE.sub(" ", text).strip()
    return text


def extract_name_variants(name: Optional[str]) -> list[str]:
    """Extract normalized candidate name variants, splitting slash-separated synonyms.

    For example, 'Palak / Spinach - Natural' yields ['palak', 'spinach', 'palak spinach'].
    """
    if not name:
        return []

    raw = _PAREN_RE.sub(" ", str(name))
    parts = [p.strip() for p in raw.split("/") if p.strip()]

    variants: list[str] = []
    seen: set[str] = set()

    for part in parts:
        norm = normalize_product_name(part)
        if norm and norm not in seen:
            variants.append(norm)
            seen.add(norm)

    full_norm = normalize_product_name(str(name))
    if full_norm and full_norm not in seen:
        variants.append(full_norm)
        seen.add(full_norm)

    return variants


def normalize_unit_and_quantity(
    quantity: Any,
    unit: Any,
) -> tuple[Optional[float], Optional[str]]:
    """Normalize quantity and unit into canonical base units (gm, ml, piece, bundle, punnet).

    Handles combined unit strings such as unit='250gm' with quantity=1 or None.
    """
    unit_str = "" if unit is None else str(unit).strip().lower()
    qty_val: Optional[float] = None
    if quantity is not None and not isinstance(quantity, bool):
        try:
            qty_val = float(quantity)
        except (TypeError, ValueError):
            qty_val = None

    if not unit_str:
        return qty_val, None

    # Handle combined strings like "250gm" in the unit column
    combined_match = _COMBINED_UNIT_RE.match(unit_str)
    if combined_match:
        embedded_qty = float(combined_match.group(1))
        embedded_unit = combined_match.group(2).lower()
        if embedded_unit in UNIT_CONVERSIONS:
            canon_unit, mult = UNIT_CONVERSIONS[embedded_unit]
            base_qty = embedded_qty * mult
            if qty_val is not None and qty_val > 0 and qty_val != 1.0:
                base_qty *= qty_val
            return base_qty, canon_unit

    if unit_str in UNIT_CONVERSIONS:
        canon_unit, mult = UNIT_CONVERSIONS[unit_str]
        if qty_val is None:
            return None, canon_unit
        return qty_val * mult, canon_unit

    return qty_val, unit_str


def parse_pack_from_text(text: Optional[str]) -> tuple[Optional[float], Optional[str]]:
    """Extract normalized pack quantity and unit from descriptive child_product_name text.

    Supports numeric ranges (e.g., '950 - 1050 gm' -> (1000.0, 'gm')),
    single quantities (e.g., '500 gm'), and common Hindi pack phrases.
    """
    if not text:
        return None, None

    s = str(text).strip()
    range_match = _RANGE_PACK_RE.search(s)
    if range_match:
        low = float(range_match.group(1))
        high = float(range_match.group(2))
        unit_tok = range_match.group(3).lower()
        if unit_tok in UNIT_CONVERSIONS:
            canon_unit, mult = UNIT_CONVERSIONS[unit_tok]
            return ((low + high) / 2.0) * mult, canon_unit

    single_match = _SINGLE_PACK_RE.search(s)
    if single_match:
        val = float(single_match.group(1))
        unit_tok = single_match.group(2).lower()
        if unit_tok in UNIT_CONVERSIONS:
            canon_unit, mult = UNIT_CONVERSIONS[unit_tok]
            return val * mult, canon_unit

    for phrase, result in _HINDI_PACK_MAP:
        if phrase in s:
            return result

    return None, None
