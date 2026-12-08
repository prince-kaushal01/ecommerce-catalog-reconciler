"""Format-safe Excel loader and writer with magic-byte sniffing."""

from __future__ import annotations

import io
import math
import warnings
from pathlib import Path
from typing import Any, Optional

import openpyxl
import pandas as pd

from src.models import AnomalyRecord, CatalogProduct, FarmerItem

OOXML_MAGIC = b"PK\x03\x04"
OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


def safe_float(value: Any) -> Optional[float]:
    """Convert a cell value to float if possible; return None for blanks/NaN/invalid."""
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        if math.isnan(value) or math.isinf(value):
            return None
        return float(value)
    if isinstance(value, str):
        cleaned = value.strip().replace(",", "")
        if not cleaned or cleaned.startswith("="):
            return None
        try:
            num = float(cleaned)
            return None if (math.isnan(num) or math.isinf(num)) else num
        except ValueError:
            return None
    return None


def safe_str(value: Any) -> str:
    """Convert a cell value to a stripped string, returning '' for None/NaN."""
    if value is None:
        return ""
    if isinstance(value, float) and math.isnan(value):
        return ""
    return str(value).strip()


def sniff_excel_format(raw_bytes: bytes) -> str:
    """Detect whether raw file bytes are OOXML (xlsx) or legacy OLE2 (xls)."""
    if raw_bytes.startswith(OOXML_MAGIC):
        return "ooxml"
    if raw_bytes.startswith(OLE2_MAGIC):
        return "ole2"
    raise ValueError(
        f"Unsupported Excel binary format (magic bytes: {raw_bytes[:8]!r}). "
        "Expected OOXML (PK\\x03\\x04) or OLE2 (D0CF11E0)."
    )


def load_workbook_safe(
    file_path: str | Path,
    *,
    data_only: bool = False,
) -> openpyxl.Workbook:
    """Load an Excel file safely by sniffing magic bytes rather than trusting extension.

    OOXML files (even with a .xls extension) are loaded via io.BytesIO with openpyxl.
    True legacy OLE2 .xls files are loaded via pandas/xlrd and converted to an
    openpyxl Workbook.
    """
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Excel file not found: {path}")

    raw_bytes = path.read_bytes()
    fmt = sniff_excel_format(raw_bytes)

    if fmt == "ooxml":
        with warnings.catch_warnings():
            warnings.filterwarnings(
                "ignore",
                message="Unknown extension is not supported",
                category=UserWarning,
            )
            return openpyxl.load_workbook(io.BytesIO(raw_bytes), data_only=data_only)

    # Legacy OLE2 .xls fallback
    try:
        excel_dict = pd.read_excel(io.BytesIO(raw_bytes), sheet_name=None, engine="xlrd")
    except ImportError as exc:
        raise RuntimeError(
            f"File '{path}' is a true legacy OLE2 .xls file, which requires 'xlrd' to read."
        ) from exc

    wb = openpyxl.Workbook()
    # Remove default sheet once we populate real sheets
    default_ws = wb.active
    for sheet_name, df in excel_dict.items():
        ws = wb.create_sheet(title=str(sheet_name)[:31])
        ws.append(list(df.columns))
        for row in df.itertuples(index=False, name=None):
            ws.append([None if (isinstance(v, float) and math.isnan(v)) else v for v in row])
    if default_ws is not None and len(wb.sheetnames) > 1:
        wb.remove(default_ws)
    return wb


def save_workbook_safe(wb: openpyxl.Workbook, output_path: str | Path) -> Path:
    """Save an openpyxl Workbook to disk, creating parent directories if needed."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path


def _build_header_map(ws: openpyxl.worksheet.worksheet.Worksheet) -> dict[str, int]:
    """Map header names (row 1) to 1-based column indices."""
    header_map: dict[str, int] = {}
    for col_idx in range(1, ws.max_column + 1):
        val = ws.cell(row=1, column=col_idx).value
        if val is not None:
            header_map[str(val).strip()] = col_idx
    return header_map


def load_farmer_extract(
    file_path: str | Path,
    sheet_name: str = "Product Orders",
) -> tuple[list[FarmerItem], list[AnomalyRecord]]:
    """Load Farmer Extract rows and flag any input data anomalies."""
    wb = load_workbook_safe(file_path, data_only=True)
    if sheet_name not in wb.sheetnames:
        raise ValueError(
            f"Sheet '{sheet_name}' not found in '{file_path}'. Available: {wb.sheetnames}"
        )

    ws = wb[sheet_name]
    col_map = _build_header_map(ws)
    required_cols = [
        "Product name",
        "Delivered Qnty",
        "Unit",
        "Pack Size",
        "Sale Price",
        "MRP",
    ]
    missing = [c for c in required_cols if c not in col_map]
    if missing:
        raise ValueError(f"Farmer Extract missing required columns: {missing}")

    items: list[FarmerItem] = []
    anomalies: list[AnomalyRecord] = []

    for row_idx in range(2, ws.max_row + 1):
        raw_row = {
            name: ws.cell(row=row_idx, column=c_idx).value
            for name, c_idx in col_map.items()
        }
        if all(v is None or (isinstance(v, str) and not v.strip()) for v in raw_row.values()):
            continue

        product_name = safe_str(raw_row.get("Product name"))
        if not product_name:
            anomalies.append(
                AnomalyRecord(
                    source="Farmer Extract",
                    row_num=row_idx,
                    product_name="<BLANK>",
                    anomaly_type="MISSING_PRODUCT_NAME",
                    severity="ERROR",
                    details="Row skipped because Product name is blank.",
                )
            )
            continue

        ordered_qty = safe_float(raw_row.get("Ordered Quantity"))
        delivered_qty = safe_float(raw_row.get("Delivered Qnty"))
        cost_price = safe_float(raw_row.get("Cost Price"))
        pack_size = safe_float(raw_row.get("Pack Size"))
        count_of_pack = safe_float(raw_row.get("Count of Pack"))
        sale_price = safe_float(raw_row.get("Sale Price"))
        mrp = safe_float(raw_row.get("MRP"))

        # Fallback if Count of Pack formula wasn't cached
        if count_of_pack is None and delivered_qty is not None and pack_size and pack_size > 0:
            count_of_pack = delivered_qty / pack_size

        if delivered_qty is None:
            anomalies.append(
                AnomalyRecord(
                    source="Farmer Extract",
                    row_num=row_idx,
                    product_name=product_name,
                    anomaly_type="MISSING_DELIVERED_QTY",
                    severity="WARNING",
                    details=f"Non-numeric or missing Delivered Qnty: {raw_row.get('Delivered Qnty')!r}.",
                )
            )
        elif delivered_qty < 0:
            anomalies.append(
                AnomalyRecord(
                    source="Farmer Extract",
                    row_num=row_idx,
                    product_name=product_name,
                    anomaly_type="NEGATIVE_DELIVERED_QTY",
                    severity="ERROR",
                    details=f"Negative Delivered Qnty: {delivered_qty}.",
                )
            )

        if sale_price is None:
            anomalies.append(
                AnomalyRecord(
                    source="Farmer Extract",
                    row_num=row_idx,
                    product_name=product_name,
                    anomaly_type="MISSING_SALE_PRICE",
                    severity="WARNING",
                    details=f"Non-numeric or missing Sale Price: {raw_row.get('Sale Price')!r}.",
                )
            )
        if mrp is None:
            anomalies.append(
                AnomalyRecord(
                    source="Farmer Extract",
                    row_num=row_idx,
                    product_name=product_name,
                    anomaly_type="MISSING_MRP",
                    severity="WARNING",
                    details=f"Non-numeric or missing MRP: {raw_row.get('MRP')!r}.",
                )
            )
        if sale_price is not None and mrp is not None and sale_price > mrp:
            anomalies.append(
                AnomalyRecord(
                    source="Farmer Extract",
                    row_num=row_idx,
                    product_name=product_name,
                    anomaly_type="SALE_PRICE_EXCEEDS_MRP",
                    severity="WARNING",
                    details=f"Sale Price ({sale_price}) > MRP ({mrp}).",
                )
            )

        items.append(
            FarmerItem(
                row_num=row_idx,
                product_name=product_name,
                category=safe_str(raw_row.get("Product Category")),
                ordered_qty=ordered_qty,
                delivered_qty=delivered_qty,
                unit=safe_str(raw_row.get("Unit")),
                cost_price=cost_price,
                pack_size=pack_size,
                count_of_pack=count_of_pack,
                sale_price=sale_price,
                mrp=mrp,
                raw_row=raw_row,
            )
        )

    return items, anomalies


def load_product_details(
    file_path: str | Path,
    sheet_name: str = "Products",
) -> tuple[openpyxl.Workbook, dict[str, int], list[CatalogProduct], list[AnomalyRecord]]:
    """Load Product Details workbook (preserving styles/formulas) and parsed catalog rows."""
    wb = load_workbook_safe(file_path, data_only=False)
    if sheet_name not in wb.sheetnames:
        raise ValueError(
            f"Sheet '{sheet_name}' not found in '{file_path}'. Available: {wb.sheetnames}"
        )

    ws = wb[sheet_name]
    col_map = _build_header_map(ws)
    required_cols = [
        "product_id",
        "parent_product_name",
        "child_product_name",
        "price",
        "mrp_price",
        "stock",
        "quantity",
        "unit",
    ]
    missing = [c for c in required_cols if c not in col_map]
    if missing:
        raise ValueError(f"Product Details missing required columns: {missing}")

    products: list[CatalogProduct] = []
    anomalies: list[AnomalyRecord] = []

    for row_idx in range(2, ws.max_row + 1):
        row_vals = {
            name: ws.cell(row=row_idx, column=c_idx).value
            for name, c_idx in col_map.items()
        }
        if all(v is None or (isinstance(v, str) and not v.strip()) for v in row_vals.values()):
            continue

        parent_name = safe_str(row_vals.get("parent_product_name"))
        child_name = safe_str(row_vals.get("child_product_name"))
        raw_stock = row_vals.get("stock")
        stock_val = safe_float(raw_stock)
        if stock_val is None and raw_stock is not None and safe_str(raw_stock) != "":
            anomalies.append(
                AnomalyRecord(
                    source="Product Details",
                    row_num=row_idx,
                    product_name=parent_name or child_name,
                    anomaly_type="INVALID_STOCK_VALUE",
                    severity="WARNING",
                    details=f"Non-numeric stock value {raw_stock!r}; will coerce to 0 if updated.",
                )
            )

        products.append(
            CatalogProduct(
                row_num=row_idx,
                product_id=safe_str(row_vals.get("product_id")),
                parent_product_name=parent_name,
                child_product_name=child_name,
                item_code=safe_str(row_vals.get("item_code")),
                price=safe_float(row_vals.get("price")),
                mrp_price=safe_float(row_vals.get("mrp_price")),
                stock=stock_val,
                quantity=safe_float(row_vals.get("quantity")),
                unit=safe_str(row_vals.get("unit")),
                product_type=safe_str(row_vals.get("type")),
                category=safe_str(row_vals.get("Category")),
                sub_category=safe_str(row_vals.get("Sub-category")),
                brand=safe_str(row_vals.get("Brand")),
                status=safe_str(row_vals.get("Status")),
            )
        )

    return wb, col_map, products, anomalies
