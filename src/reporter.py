"""Generates the multi-sheet reconciliation_report.xlsx."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from src.models import AnomalyRecord, MatchResult, UpdateRecord

_HEADER_FILL = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
_HEADER_FONT = Font(color="FFFFFF", bold=True)


def _style_sheet(ws: openpyxl.worksheet.worksheet.Worksheet) -> None:
    """Apply clean header styling, freeze top row, and auto-fit column widths."""
    ws.freeze_panes = "A2"
    for cell in ws[1]:
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = Alignment(horizontal="left", vertical="center")

    for col_idx in range(1, ws.max_column + 1):
        max_len = 0
        col_letter = get_column_letter(col_idx)
        for row_idx in range(1, ws.max_row + 1):
            val = ws.cell(row=row_idx, column=col_idx).value
            if val is not None:
                max_len = max(max_len, len(str(val)))
        ws.column_dimensions[col_letter].width = min(max(max_len + 4, 12), 55)


def generate_reconciliation_report(
    output_path: str | Path,
    *,
    farmer_file: str,
    product_file: str,
    match_results: list[MatchResult],
    updates: list[UpdateRecord],
    anomalies: list[AnomalyRecord],
    match_threshold: float,
    unmatched_threshold: float,
    ambiguity_margin: float,
    stock_source: str,
    dry_run: bool,
) -> Path:
    """Create a 5-sheet reconciliation Excel report and save it to output_path."""
    wb = openpyxl.Workbook()

    # 1. Matched_Updates
    ws_matched = wb.active
    ws_matched.title = "Matched_Updates"
    ws_matched.append(
        [
            "Farmer Row",
            "Farmer Product",
            "Catalog Row",
            "Product ID",
            "Parent Product Name",
            "Child Product Name",
            "Match Score",
            "Match Method",
            "Old Price",
            "New Price",
            "Old MRP",
            "New MRP",
            "Old Stock",
            "Stock Added",
            "New Stock",
            "Stock Source",
        ]
    )
    for u in updates:
        ws_matched.append(
            [
                u.farmer_item.row_num,
                u.farmer_item.product_name,
                u.catalog_product.row_num,
                u.catalog_product.product_id,
                u.catalog_product.parent_product_name,
                u.catalog_product.child_product_name,
                u.match_score,
                u.match_method,
                u.old_price,
                u.new_price,
                u.old_mrp,
                u.new_mrp,
                u.old_stock,
                u.stock_added,
                u.new_stock,
                u.stock_field_used,
            ]
        )
    _style_sheet(ws_matched)

    # 2. Ambiguous_Review
    ws_ambig = wb.create_sheet(title="Ambiguous_Review")
    ws_ambig.append(
        [
            "Farmer Row",
            "Farmer Product",
            "Farmer Pack Size",
            "Farmer Unit",
            "Ambiguity Reason",
            "Candidate Rank",
            "Catalog Row",
            "Product ID",
            "Parent Product Name",
            "Child Product Name",
            "Catalog Qty",
            "Catalog Unit",
            "Name Score",
            "Pack Match",
            "Current Price",
            "Current MRP",
            "Current Stock",
        ]
    )
    ambiguous_results = [r for r in match_results if r.status == "AMBIGUOUS"]
    for res in ambiguous_results:
        f = res.farmer_item
        for rank, cand in enumerate(res.candidates, start=1):
            p = cand.catalog_product
            ws_ambig.append(
                [
                    f.row_num,
                    f.product_name,
                    f.pack_size,
                    f.unit,
                    res.reason,
                    rank,
                    p.row_num,
                    p.product_id,
                    p.parent_product_name,
                    p.child_product_name,
                    p.quantity,
                    p.unit,
                    cand.name_score,
                    str(cand.pack_match),
                    p.price,
                    p.mrp_price,
                    p.stock,
                ]
            )
    _style_sheet(ws_ambig)

    # 3. Unmatched_Products
    ws_unmatched = wb.create_sheet(title="Unmatched_Products")
    ws_unmatched.append(
        [
            "Farmer Row",
            "Product Name",
            "Category",
            "Ordered Qty",
            "Delivered Qty",
            "Unit",
            "Pack Size",
            "Sale Price",
            "MRP",
            "Best Catalog Candidate",
            "Best Score",
            "Reason",
        ]
    )
    unmatched_results = [r for r in match_results if r.status == "UNMATCHED"]
    for res in unmatched_results:
        f = res.farmer_item
        best = res.candidates[0] if res.candidates else None
        ws_unmatched.append(
            [
                f.row_num,
                f.product_name,
                f.category,
                f.ordered_qty,
                f.delivered_qty,
                f.unit,
                f.pack_size,
                f.sale_price,
                f.mrp,
                best.catalog_product.parent_product_name if best else "",
                best.name_score if best else 0.0,
                res.reason,
            ]
        )
    _style_sheet(ws_unmatched)

    # 4. Data_Anomalies
    ws_anom = wb.create_sheet(title="Data_Anomalies")
    ws_anom.append(
        ["Source", "Row", "Product Name", "Anomaly Type", "Severity", "Details"]
    )
    for a in anomalies:
        ws_anom.append(
            [a.source, a.row_num, a.product_name, a.anomaly_type, a.severity, a.details]
        )
    _style_sheet(ws_anom)

    # 5. Summary
    ws_summary = wb.create_sheet(title="Summary")
    ws_summary.append(["Metric", "Value"])
    summary_rows: list[tuple[str, Any]] = [
        ("Run Timestamp (UTC)", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")),
        ("Farmer Extract File", str(farmer_file)),
        ("Product Details File", str(product_file)),
        ("Dry Run", str(dry_run)),
        ("Stock Source", stock_source),
        ("Auto-Match Threshold", match_threshold),
        ("Unmatched Threshold", unmatched_threshold),
        ("Ambiguity Margin", ambiguity_margin),
        ("Total Farmer Products", len(match_results)),
        ("Auto-Matched Updates", len(updates)),
        ("Ambiguous (Manual Review)", len(ambiguous_results)),
        ("Unmatched (Potential New Products)", len(unmatched_results)),
        ("Total Data Anomalies", len(anomalies)),
    ]
    for metric, val in summary_rows:
        ws_summary.append([metric, val])
    _style_sheet(ws_summary)

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path
