"""Unit tests for product name, synonym, and unit/pack-size normalization."""

from src.normalizer import (
    extract_name_variants,
    normalize_product_name,
    normalize_unit_and_quantity,
    parse_pack_from_text,
)


def test_normalize_product_name_strips_parentheticals_and_suffixes() -> None:
    assert normalize_product_name("Desi Cow Fresh A2 Milk (देसी गाय दूध)") == "desi cow a2 milk"
    assert normalize_product_name("Raw Banana (For Curry) - Natural") == "raw banana"
    assert normalize_product_name("Cauliflower, 1 pc") == "cauliflower"
    assert normalize_product_name("Yellow Capsicum - Natural ") == "yellow capsicum"


def test_extract_name_variants_splits_slash_synonyms() -> None:
    variants = extract_name_variants("Palak / Spinach - Natural")
    assert "palak" in variants
    assert "spinach" in variants

    rose_variants = extract_name_variants("Rose Apple/Panneer - Natural")
    assert "rose apple" in rose_variants
    assert "panneer" in rose_variants


def test_normalize_unit_and_quantity_conversions() -> None:
    assert normalize_unit_and_quantity(0.25, "kg") == (250.0, "gm")
    assert normalize_unit_and_quantity(500, "gm") == (500.0, "gm")
    assert normalize_unit_and_quantity(1, "ltr") == (1000.0, "ml")
    assert normalize_unit_and_quantity(1, "Piece") == (1.0, "piece")
    assert normalize_unit_and_quantity(1, "Bundle") == (1.0, "bundle")
    assert normalize_unit_and_quantity(1, "250gm") == (250.0, "gm")


def test_parse_pack_from_text() -> None:
    assert parse_pack_from_text("950 - 1050 gm") == (1000.0, "gm")
    assert parse_pack_from_text("450-550 gm") == (500.0, "gm")
    assert parse_pack_from_text("आधा किलो") == (500.0, "gm")
    assert parse_pack_from_text("-") == (None, None)
