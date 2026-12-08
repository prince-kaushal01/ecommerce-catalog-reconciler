# E-Commerce Catalog Update Automation

A production-ready, reusable Python CLI tool that reconciles and updates an e-commerce product catalog (`Product Details XL.xls`) from supplier/farmer delivery sheets (`Farmer Extract XL.xls`) using format-safe Excel loading, multi-stage fuzzy matching (`rapidfuzz`), pack-size/unit disambiguation, and structured reconciliation reporting.

## Key Features

- **Format-Safe Excel Loader (`src/loader.py`)**: Sniffs file magic bytes rather than trusting file extensions. Handles OOXML (`.xlsx` ZIP `PK\x03\x04`) files saved with a `.xls` extension via `io.BytesIO` and `openpyxl`, while supporting true legacy OLE2 `.xls` files via `pandas`/`xlrd`. Preserves all untouched rows, columns, Hindi/English text, and cell formatting.
- **Name & Unit Normalization (`src/normalizer.py`)**:
  - Strips parentheticals (e.g., Hindi translations, promo notes), trailing inline pack tokens (e.g., `, 1 pc`), punctuation, and common catalog suffixes (`- Natural`, `- Organic`).
  - Splits slash-separated synonyms (e.g., `Palak / Spinach - Natural` -> `["palak", "spinach", "palak spinach"]`).
  - Normalizes units (`kg` <-> `gm`, `ltr` <-> `ml`, `pc`/`piece`, `bundle`, `punnet`), handles combined unit strings (`250gm`), and parses descriptive pack ranges (e.g., `950 - 1050 gm` -> `1000 gm`) and common Hindi pack labels.
- **Multi-Stage Matching & Disambiguation (`src/matcher.py`)**:
  - Combines exact normalized matching with `rapidfuzz` (`token_sort_ratio`, `token_set_ratio`, `partial_ratio`).
  - Disambiguates multi-variant parent products (e.g., `Yellow Capsicum` `250 gm` vs `500 gm`) using normalized pack size and unit.
  - Routes results into three decision buckets:
    - **Auto-Matched**: High-confidence (`>= --match-threshold`) with clear variant resolution.
    - **Ambiguous**: Borderline scores (`--unmatched-threshold` to `--match-threshold`), close ties within `--ambiguity-margin`, or pack-size mismatches across variants. Never blindly overwritten.
    - **Unmatched**: Below `--unmatched-threshold`, reported as potential new catalog additions.
- **Safe Updates & Anomaly Tracking (`src/updater.py`)**:
  - Overwrites `price` with `Sale Price` and `mrp_price` with `MRP`.
  - Adds `Delivered Qnty` (default) or `Count of Pack` (configurable via `--stock-source`) to existing `stock`.
  - Coerces missing/non-numeric `stock` to `0` and logs anomalies (`Sale Price > MRP`, negative quantities, disabled `Status`, invalid values).
- **Multi-Sheet Reconciliation Report (`src/reporter.py`)**:
  - Generates `reconciliation_report.xlsx` with 5 sheets: `Matched_Updates`, `Ambiguous_Review`, `Unmatched_Products`, `Data_Anomalies`, and `Summary`.

## Project Structure

```text
Ai_automation/
├── main.py
├── requirements.txt
├── README.md
├── src/
│   ├── __init__.py
│   ├── cli.py
│   ├── loader.py
│   ├── matcher.py
│   ├── models.py
│   ├── normalizer.py
│   ├── reporter.py
│   └── updater.py
├── tests/
│   ├── __init__.py
│   ├── test_loader_and_updater.py
│   ├── test_matcher.py
│   └── test_normalizer.py
└── output/
    ├── Updated_Product_Details.xlsx
    └── reconciliation_report.xlsx
```

## Setup & Execution

1. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

2. **Run the test suite**:
   ```bash
   pytest -v
   ```

3. **Run the catalog update CLI**:
   ```bash
   python main.py \
     --product-file "Product Details XL.xls" \
     --farmer-file "Farmer Extract XL.xls" \
     --output-file "output/Updated_Product_Details.xlsx" \
     --report-file "output/reconciliation_report.xlsx"
   ```

### Optional CLI Flags

- `--match-threshold` (default: `85.0`): Minimum similarity score (0–100) for auto-matching.
- `--unmatched-threshold` (default: `70.0`): Minimum similarity score below which items are marked unmatched.
- `--ambiguity-margin` (default: `5.0`): Score margin within which close candidates are flagged for manual review.
- `--stock-source` (choices: `delivered_qty`, `count_of_pack`; default: `delivered_qty`): Which Farmer Extract quantity column to add to catalog `stock`.
- `--dry-run`: Run matching and generate `reconciliation_report.xlsx` without writing `Updated_Product_Details.xlsx`.
