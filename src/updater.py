"""Applies matched updates safely to the Product Details workbook."""

from __future__ import annotations

from typing import Literal, Union

import openpyxl

from src.models import AnomalyRecord, MatchResult, UpdateRecord

StockSource = Literal["delivered_qty", "count_of_pack"]


def _format_excel_number(val: float) -> Union[int, float]:
    """Return int if val is an exact whole number, else rounded float."""
    if float(val).is_integer():
        return int(val)
    return round(val, 4)


def apply_updates(
    wb: openpyxl.Workbook,
    col_map: dict[str, int],
    match_results: list[MatchResult],
    *,
    sheet_name: str = "Products",
    stock_source: StockSource = "delivered_qty",
    dry_run: bool = False,
) -> tuple[list[UpdateRecord], list[AnomalyRecord]]:
    """Apply price, MRP, and stock updates for all AUTO_MATCHED items.

    Only modifies the target cells (price, mrp_price, stock) of matched rows,
    leaving all other rows, columns, and cell styles completely untouched.
    """
    ws = wb[sheet_name]
    price_col = col_map["price"]
    mrp_col = col_map["mrp_price"]
    stock_col = col_map["stock"]

    updates: list[UpdateRecord] = []
    anomalies: list[AnomalyRecord] = []

    stock_label = "Delivered Qnty" if stock_source == "delivered_qty" else "Count of Pack"

    for res in match_results:
        if res.status != "AUTO_MATCHED" or res.matched_product is None:
            continue

        farmer = res.farmer_item
        prod = res.matched_product
        top_cand = res.candidates[0] if res.candidates else None
        match_score = top_cand.name_score if top_cand else 100.0
        match_method = top_cand.match_method if top_cand else "exact_normalized"

        if prod.status and prod.status.lower() != "enabled":
            anomalies.append(
                AnomalyRecord(
                    source="Update",
                    row_num=prod.row_num,
                    product_name=prod.parent_product_name,
                    anomaly_type="DISABLED_PRODUCT_STATUS",
                    severity="WARNING",
                    details=(
                        f"Matched catalog product (ID={prod.product_id}) has Status={prod.status!r}."
                    ),
                )
            )

        old_stock_raw = prod.stock
        if old_stock_raw is None:
            old_stock = 0.0
            anomalies.append(
                AnomalyRecord(
                    source="Update",
                    row_num=prod.row_num,
                    product_name=prod.parent_product_name,
                    anomaly_type="COERCED_MISSING_STOCK",
                    severity="INFO",
                    details="Missing/non-numeric catalog stock coerced to 0 before adding.",
                )
            )
        else:
            old_stock = float(old_stock_raw)
            if old_stock < 0:
                anomalies.append(
                    AnomalyRecord(
                        source="Update",
                        row_num=prod.row_num,
                        product_name=prod.parent_product_name,
                        anomaly_type="NEGATIVE_CATALOG_STOCK",
                        severity="WARNING",
                        details=f"Existing catalog stock is negative ({old_stock}).",
                    )
                )

        raw_delta = (
            farmer.delivered_qty if stock_source == "delivered_qty" else farmer.count_of_pack
        )
        stock_added = float(raw_delta) if raw_delta is not None else 0.0
        new_stock = old_stock + stock_added

        new_price = farmer.sale_price if farmer.sale_price is not None else prod.price
        new_mrp = farmer.mrp if farmer.mrp is not None else prod.mrp_price

        if not dry_run:
            if new_price is not None:
                ws.cell(row=prod.row_num, column=price_col).value = _format_excel_number(
                    new_price
                )
            if new_mrp is not None:
                ws.cell(row=prod.row_num, column=mrp_col).value = _format_excel_number(
                    new_mrp
                )
            ws.cell(row=prod.row_num, column=stock_col).value = _format_excel_number(
                new_stock
            )

        updates.append(
            UpdateRecord(
                farmer_item=farmer,
                catalog_product=prod,
                match_score=match_score,
                match_method=match_method,
                old_price=prod.price,
                new_price=new_price,
                old_mrp=prod.mrp_price,
                new_mrp=new_mrp,
                old_stock=old_stock,
                stock_added=stock_added,
                new_stock=new_stock,
                stock_field_used=stock_label,
            )
        )

    return updates, anomalies
