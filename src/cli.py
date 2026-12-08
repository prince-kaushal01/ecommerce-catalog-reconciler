"""Command-line interface for the e-commerce catalog update automation."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
from typing import Optional, Sequence

from src.loader import load_farmer_extract, load_product_details, save_workbook_safe
from src.matcher import ProductMatcher
from src.reporter import generate_reconciliation_report
from src.updater import StockSource, apply_updates

logger = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    """Create the argument parser for the catalog update CLI."""
    parser = argparse.ArgumentParser(
        prog="catalog-updater",
        description=(
            "Update Product Details catalog (price, mrp_price, stock) from "
            "Farmer Extract orders with fuzzy matching, variant disambiguation, "
            "and reconciliation reporting."
        ),
    )
    parser.add_argument(
        "--product-file",
        default="Product Details XL.xls",
        help="Path to the Product Details Excel file (default: Product Details XL.xls)",
    )
    parser.add_argument(
        "--farmer-file",
        default="Farmer Extract XL.xls",
        help="Path to the Farmer Extract Excel file (default: Farmer Extract XL.xls)",
    )
    parser.add_argument(
        "--output-file",
        default="output/Updated_Product_Details.xlsx",
        help="Path to save the updated Product Details workbook (default: output/Updated_Product_Details.xlsx)",
    )
    parser.add_argument(
        "--report-file",
        default="output/reconciliation_report.xlsx",
        help="Path to save the reconciliation report (default: output/reconciliation_report.xlsx)",
    )
    parser.add_argument(
        "--match-threshold",
        type=float,
        default=85.0,
        help="Minimum similarity score (0-100) for auto-matching (default: 85.0)",
    )
    parser.add_argument(
        "--unmatched-threshold",
        type=float,
        default=70.0,
        help="Minimum similarity score (0-100) below which items are marked unmatched (default: 70.0)",
    )
    parser.add_argument(
        "--ambiguity-margin",
        type=float,
        default=5.0,
        help="Score margin within which close candidates are flagged as ambiguous (default: 5.0)",
    )
    parser.add_argument(
        "--stock-source",
        choices=["delivered_qty", "count_of_pack"],
        default="delivered_qty",
        help="Which Farmer Extract column to add to catalog stock (default: delivered_qty)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run matching and generate reconciliation report without writing Updated_Product_Details.xlsx",
    )
    return parser


def run_pipeline(
    *,
    product_file: str | Path,
    farmer_file: str | Path,
    output_file: str | Path,
    report_file: str | Path,
    match_threshold: float = 85.0,
    unmatched_threshold: float = 70.0,
    ambiguity_margin: float = 5.0,
    stock_source: StockSource = "delivered_qty",
    dry_run: bool = False,
) -> dict[str, int]:
    """Execute the full catalog update pipeline and return summary counts."""
    farmer_items, farmer_anomalies = load_farmer_extract(farmer_file)
    wb, col_map, catalog_products, catalog_anomalies = load_product_details(product_file)

    matcher = ProductMatcher(
        catalog_products,
        match_threshold=match_threshold,
        unmatched_threshold=unmatched_threshold,
        ambiguity_margin=ambiguity_margin,
    )
    match_results = matcher.match_all(farmer_items)

    updates, update_anomalies = apply_updates(
        wb,
        col_map,
        match_results,
        stock_source=stock_source,
        dry_run=dry_run,
    )

    all_anomalies = farmer_anomalies + catalog_anomalies + update_anomalies

    if not dry_run:
        save_workbook_safe(wb, output_file)
        logger.info("Saved updated catalog to %s", output_file)
    else:
        logger.info("Dry-run mode enabled: skipped writing %s", output_file)

    generate_reconciliation_report(
        report_file,
        farmer_file=str(farmer_file),
        product_file=str(product_file),
        match_results=match_results,
        updates=updates,
        anomalies=all_anomalies,
        match_threshold=match_threshold,
        unmatched_threshold=unmatched_threshold,
        ambiguity_margin=ambiguity_margin,
        stock_source=stock_source,
        dry_run=dry_run,
    )
    logger.info("Saved reconciliation report to %s", report_file)

    summary = {
        "total_farmer_items": len(farmer_items),
        "auto_matched": len(updates),
        "ambiguous": sum(1 for r in match_results if r.status == "AMBIGUOUS"),
        "unmatched": sum(1 for r in match_results if r.status == "UNMATCHED"),
        "anomalies": len(all_anomalies),
    }
    return summary


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entrypoint."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s: %(message)s",
    )
    parser = build_parser()
    args = parser.parse_args(argv)

    summary = run_pipeline(
        product_file=args.product_file,
        farmer_file=args.farmer_file,
        output_file=args.output_file,
        report_file=args.report_file,
        match_threshold=args.match_threshold,
        unmatched_threshold=args.unmatched_threshold,
        ambiguity_margin=args.ambiguity_margin,
        stock_source=args.stock_source,
        dry_run=args.dry_run,
    )

    print("\n=== Catalog Update Summary ===")
    for key, value in summary.items():
        print(f"  {key}: {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
