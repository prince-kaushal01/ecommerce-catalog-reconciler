"""Unit tests for fuzzy matching, variant disambiguation, and ambiguity buckets."""

from src.matcher import ProductMatcher
from src.models import CatalogProduct, FarmerItem


def _make_catalog_product(
    row_num: int,
    product_id: str,
    parent: str,
    child: str = "-",
    qty: float | None = 1.0,
    unit: str = "Piece",
    price: float | None = 50.0,
    mrp: float | None = 60.0,
    stock: float | None = 10.0,
    status: str = "Enabled",
) -> CatalogProduct:
    return CatalogProduct(
        row_num=row_num,
        product_id=product_id,
        parent_product_name=parent,
        child_product_name=child,
        item_code=f"CODE{row_num}",
        price=price,
        mrp_price=mrp,
        stock=stock,
        quantity=qty,
        unit=unit,
        product_type="child_product",
        category="Veggies & Fruits",
        sub_category="Fresh",
        brand="Sudh Desi",
        status=status,
    )


def _make_farmer_item(
    name: str,
    pack_size: float | None = 1.0,
    unit: str = "Piece",
    delivered: float | None = 5.0,
    sale_price: float | None = 55.0,
    mrp: float | None = 60.0,
) -> FarmerItem:
    return FarmerItem(
        row_num=2,
        product_name=name,
        category="Vegetables",
        ordered_qty=delivered,
        delivered_qty=delivered,
        unit=unit,
        cost_price=40.0,
        pack_size=pack_size,
        count_of_pack=delivered,
        sale_price=sale_price,
        mrp=mrp,
    )


def test_exact_synonym_match() -> None:
    catalog = [
        _make_catalog_product(2, "5", "Palak / Spinach - Natural", "-", 1, "Bundle"),
        _make_catalog_product(3, "17", "Malbar Spinach - Natural", "-", 1, "Bundle"),
    ]
    matcher = ProductMatcher(catalog)
    result = matcher.match_item(_make_farmer_item("Palak", pack_size=1, unit="Bundle"))
    assert result.status == "AUTO_MATCHED"
    assert result.matched_product is not None
    assert result.matched_product.product_id == "5"


def test_variant_disambiguation_by_pack_size() -> None:
    catalog = [
        _make_catalog_product(517, "0x4r", "Yellow Capsicum - Natural ", "ढाई सौ ग्राम", 250, "gm"),
        _make_catalog_product(518, "10", "Yellow Capsicum - Natural ", "450-550 gm", 500, "gm"),
    ]
    matcher = ProductMatcher(catalog)
    result = matcher.match_item(
        _make_farmer_item("Yellow Capsicum", pack_size=0.25, unit="kg")
    )
    assert result.status == "AUTO_MATCHED"
    assert result.matched_product is not None
    assert result.matched_product.product_id == "0x4r"


def test_pack_size_mismatch_flags_ambiguous_for_manual_review() -> None:
    catalog = [
        _make_catalog_product(68, "22", "Rose Apple/Panneer - Natural", "आधा किलो", 500, "gm"),
        _make_catalog_product(69, "23", "Rose Apple/Panneer - Natural", "एक किलो", 1, "kg"),
    ]
    matcher = ProductMatcher(catalog)
    result = matcher.match_item(
        _make_farmer_item("Rose Apple", pack_size=0.25, unit="kg")
    )
    assert result.status == "AMBIGUOUS"
    assert result.matched_product is None
    assert len(result.candidates) == 2


def test_fuzzy_match_handles_minor_spelling_variation() -> None:
    catalog = [
        _make_catalog_product(10, "101", "Green Brocoli - Natural", "350 gm", 350, "gm"),
    ]
    matcher = ProductMatcher(catalog)
    result = matcher.match_item(
        _make_farmer_item("Green Broccoli", pack_size=0.35, unit="kg")
    )
    assert result.status == "AUTO_MATCHED"
    assert result.matched_product is not None
    assert result.matched_product.product_id == "101"


def test_unmatched_avoids_false_positive_substring_match() -> None:
    catalog = [
        _make_catalog_product(
            673,
            "MTY5Nw==",
            "Kanji Traditional Drink (Beetroot) - Natural (25 rs refund on glass jar return)",
            "ढाई सौ",
            250,
            "ml",
        ),
    ]
    matcher = ProductMatcher(catalog)
    result = matcher.match_item(
        _make_farmer_item("Beetroot Ooty", pack_size=0.5, unit="kg")
    )
    assert result.status == "UNMATCHED"
    assert result.matched_product is None


def test_child_description_pack_fallback_matches_papaya() -> None:
    catalog = [
        _make_catalog_product(522, "111", "Papaya", "950 - 1050 gm", 1, "Piece"),
    ]
    matcher = ProductMatcher(catalog)
    result = matcher.match_item(_make_farmer_item("Papaya", pack_size=1, unit="kg"))
    assert result.status == "AUTO_MATCHED"
    assert result.matched_product is not None
    assert result.matched_product.product_id == "111"
