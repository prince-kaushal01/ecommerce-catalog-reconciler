"""Shared data models for the catalog update automation pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Optional


@dataclass
class FarmerItem:
    """Represents a single product order row from Farmer Extract."""

    row_num: int
    product_name: str
    category: str
    ordered_qty: Optional[float]
    delivered_qty: Optional[float]
    unit: str
    cost_price: Optional[float]
    pack_size: Optional[float]
    count_of_pack: Optional[float]
    sale_price: Optional[float]
    mrp: Optional[float]
    raw_row: dict[str, Any] = field(default_factory=dict)


@dataclass
class CatalogProduct:
    """Represents a single product row from Product Details."""

    row_num: int
    product_id: str
    parent_product_name: str
    child_product_name: str
    item_code: str
    price: Optional[float]
    mrp_price: Optional[float]
    stock: Optional[float]
    quantity: Optional[float]
    unit: str
    product_type: str
    category: str
    sub_category: str
    brand: str
    status: str


@dataclass
class CandidateMatch:
    """A candidate catalog product scored against a farmer item."""

    catalog_product: CatalogProduct
    name_score: float
    pack_match: Optional[bool]
    combined_score: float
    match_method: str
    reason: str


@dataclass
class MatchResult:
    """Final matching decision for a single farmer item."""

    farmer_item: FarmerItem
    status: Literal["AUTO_MATCHED", "AMBIGUOUS", "UNMATCHED"]
    matched_product: Optional[CatalogProduct]
    candidates: list[CandidateMatch] = field(default_factory=list)
    reason: str = ""


@dataclass
class UpdateRecord:
    """Tracks before/after values for an applied catalog update."""

    farmer_item: FarmerItem
    catalog_product: CatalogProduct
    match_score: float
    match_method: str
    old_price: Optional[float]
    new_price: Optional[float]
    old_mrp: Optional[float]
    new_mrp: Optional[float]
    old_stock: float
    stock_added: float
    new_stock: float
    stock_field_used: str


@dataclass
class AnomalyRecord:
    """Represents a data quality issue or business rule anomaly."""

    source: str
    row_num: int
    product_name: str
    anomaly_type: str
    severity: Literal["INFO", "WARNING", "ERROR"]
    details: str
