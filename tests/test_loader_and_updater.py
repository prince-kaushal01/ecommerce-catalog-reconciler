"""Unit and integration tests for loader, updater, reporter, and CLI."""

from pathlib import Path

import openpyxl

from src.cli import run_pipeline
from src.loader import load_farmer_extract, load_product_details, load_workbook_safe, safe_float


def _create_ooxml_with_xls_extension(
    path: Path,
    sheet_name: str,
    headers: list[str],
    rows: list[list[object]],
) -> Path:
    """Create an OOXML (.xlsx) workbook saved with a .xls extension."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet_name
    ws.append(headers)
    for row in rows:
        ws.append(row)
    wb.save(path)
    return path


def test_safe_float_handles_missing_and_invalid_values() -> None:
    assert safe_float(None) is None
    assert safe_float("") is None
    assert safe_float("  ") is None
    assert safe_float("N/A") is None
    assert safe_float("=D2/G2") is None
    assert safe_float(float("nan")) is None
    assert safe_float("1,250.5") == 1250.5
    assert safe_float(45) == 45.0


def test_loader_sniffs_ooxml_with_xls_extension(tmp_path: Path) -> None:
    xls_path = tmp_path / "fake_legacy.xls"
    _create_ooxml_with_xls_extension(
        xls_path,
        "Products",
        ["product_id", "parent_product_name", "child_product_name", "price", "mrp_price", "stock", "quantity", "unit"],
        [["1", "Palak", "-", 25, 30, 10, 1, "Bundle"]],
    )
    wb = load_workbook_safe(xls_path)
    assert "Products" in wb.sheetnames
    assert wb["Products"].cell(row=2, column=2).value == "Palak"


def test_end_to_end_pipeline_handles_anomalies_and_preserves_formatting(tmp_path: Path) -> None:
    farmer_file = tmp_path / "farmer.xls"
    product_file = tmp_path / "products.xls"
    output_file = tmp_path / "out" / "Updated_Product_Details.xlsx"
    report_file = tmp_path / "out" / "reconciliation_report.xlsx"

    _create_ooxml_with_xls_extension(
        farmer_file,
        "Product Orders",
        [
            "Product name",
            "Product Category",
            "Ordered Quantity",
            "Delivered Qnty",
            "Unit",
            "Cost Price",
            "Pack Size",
            "Count of Pack",
            "Sale Price",
            "MRP",
        ],
        [
            # Valid match with Sale Price > MRP anomaly and missing catalog stock
            ["Palak", "Leafy Vegetables", 10, 8, "Bundle", 20, 1, 8, 35, 30],
            # Negative delivered qty anomaly + disabled catalog product
            ["Raw Banana", "Vegetables", 5, -2, "Piece", 15, 1, -2, 22, 25],
            # Unmatched item
            ["Dragon Fruit", "Fruits", 3, 3, "kg", 100, 0.5, 6, 150, 160],
        ],
    )

    _create_ooxml_with_xls_extension(
        product_file,
        "Products",
        [
            "product_id",
            "parent_product_name",
            "child_product_name",
            "item_code",
            "price",
            "mrp_price",
            "stock",
            "quantity",
            "unit",
            "type",
            "Category",
            "Sub-category",
            "Brand",
            "Status",
        ],
        [
            ["5", "Palak / Spinach - Natural", "-", "CODE5", 29, 30, "bad_stock", 1, "Bundle", "simple_product", "Veggies", "Leafy", "Sudh Desi", "Enabled"],
            ["15", "Raw Banana (For Curry) - Natural", "एक", "CODE15", 25, 25, 10, 1, "Piece", "child_product", "Veggies", "Fresh", "Sudh Desi", "Disabled"],
        ],
    )

    summary = run_pipeline(
        product_file=product_file,
        farmer_file=farmer_file,
        output_file=output_file,
        report_file=report_file,
        dry_run=False,
    )

    assert summary["total_farmer_items"] == 3
    assert summary["auto_matched"] == 2
    assert summary["unmatched"] == 1
    assert summary["anomalies"] >= 4  # invalid stock, coerced stock, sale>mrp, neg qty, disabled

    assert output_file.exists()
    assert report_file.exists()

    updated_wb = openpyxl.load_workbook(output_file)
    ws = updated_wb["Products"]
    # Palak: price=35, mrp=30, stock=0+8=8
    assert ws.cell(row=2, column=5).value == 35
    assert ws.cell(row=2, column=6).value == 30
    assert ws.cell(row=2, column=7).value == 8
    # Hindi child_product_name preserved
    assert ws.cell(row=3, column=3).value == "एक"

    report_wb = openpyxl.load_workbook(report_file)
    assert set(report_wb.sheetnames) == {
        "Matched_Updates",
        "Ambiguous_Review",
        "Unmatched_Products",
        "Data_Anomalies",
        "Summary",
    }


def test_dry_run_and_count_of_pack_option(tmp_path: Path) -> None:
    farmer_file = tmp_path / "farmer.xls"
    product_file = tmp_path / "products.xls"
    output_file = tmp_path / "out" / "Updated_Product_Details.xlsx"
    report_file = tmp_path / "out" / "reconciliation_report.xlsx"

    _create_ooxml_with_xls_extension(
        farmer_file,
        "Product Orders",
        ["Product name", "Product Category", "Ordered Quantity", "Delivered Qnty", "Unit", "Cost Price", "Pack Size", "Count of Pack", "Sale Price", "MRP"],
        [["Yellow Capsicum", "Vegetables", 2, 2, "kg", 150, 0.25, 8, 55, 55]],
    )
    _create_ooxml_with_xls_extension(
        product_file,
        "Products",
        ["product_id", "parent_product_name", "child_product_name", "item_code", "price", "mrp_price", "stock", "quantity", "unit", "type", "Category", "Sub-category", "Brand", "Status"],
        [["0x4r", "Yellow Capsicum - Natural", "ढाई सौ ग्राम", "CODE1", 69, 70, 10, 250, "gm", "child_product", "Veggies", "Fresh", "Sudh Desi", "Enabled"]],
    )

    summary = run_pipeline(
        product_file=product_file,
        farmer_file=farmer_file,
        output_file=output_file,
        report_file=report_file,
        stock_source="count_of_pack",
        dry_run=True,
    )
    assert summary["auto_matched"] == 1
    assert not output_file.exists()
    assert report_file.exists()

    report_wb = openpyxl.load_workbook(report_file)
    ws_matched = report_wb["Matched_Updates"]
    # Stock Added should be 8 (Count of Pack), New Stock should be 10 + 8 = 18
    assert ws_matched.cell(row=2, column=14).value == 8
    assert ws_matched.cell(row=2, column=15).value == 18
