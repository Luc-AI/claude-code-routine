"""Load companies from companies.xlsx, returning structured records."""

import logging
import sys

import pandas as pd

log = logging.getLogger(__name__)


def load_companies(path: str = "companies.xlsx") -> list[dict]:
    """
    Read the 'All Companies' sheet, detect the header row (the one containing
    'Company'), and return a list of {company, location, description} dicts.
    Skips blank rows and metadata rows above the header.
    """
    try:
        raw = pd.read_excel(path, sheet_name="All Companies", header=None, dtype=str)
    except FileNotFoundError:
        log.error(f"companies.xlsx not found at '{path}'. Place it in the repo root.")
        sys.exit(1)
    except Exception as e:
        log.error(f"Failed to open {path}: {e}")
        sys.exit(1)

    # Locate the header row -- the one containing the literal text "Company"
    header_row_idx = None
    for i, row in raw.iterrows():
        if row.astype(str).str.strip().str.lower().eq("company").any():
            header_row_idx = i
            break

    if header_row_idx is None:
        raise ValueError(
            "Could not find a header row containing 'Company' in sheet 'All Companies'. "
            "Check the sheet structure."
        )

    # Re-read with the proper header row
    df = pd.read_excel(
        path, sheet_name="All Companies", header=header_row_idx, dtype=str
    )
    df.columns = df.columns.astype(str).str.strip()
    log.debug(f"Detected columns: {list(df.columns)}")

    # Map canonical names to actual column names (flexible match)
    col_company = _find_col(df, ["company"])
    col_location = _find_col(df, ["hq", "location", "main location", "headquarters"])
    col_description = _find_col(df, ["what they do", "description", "category", "business"])

    if col_company is None:
        raise ValueError("No 'Company' column found after header detection.")

    companies = []
    for _, row in df.iterrows():
        name = _clean(row.get(col_company, ""))
        if not name or name.lower() in ("nan", "company", "n/a", ""):
            continue
        companies.append(
            {
                "company": name,
                "location": _clean(row.get(col_location, "")) if col_location else "",
                "description": _clean(row.get(col_description, "")) if col_description else "",
            }
        )

    log.info(f"Loaded {len(companies)} companies from {path}")
    return companies


def _find_col(df: pd.DataFrame, keywords: list[str]) -> str | None:
    """
    Return the first column whose name contains any keyword (case-insensitive).
    Keywords are checked in priority order: the first keyword that matches any
    column wins. This ensures 'What they do' is preferred over 'Category' even
    when 'Category' appears earlier in the sheet.
    """
    col_names_lower: list[tuple[str, str]] = [
        (col.lower(), col) for col in df.columns
    ]
    for kw in keywords:
        for col_lower, col in col_names_lower:
            if kw in col_lower:
                return col
    return None


def _clean(value) -> str:
    s = str(value).strip()
    return "" if s.lower() == "nan" else s


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    companies = load_companies()
    print(f"Loaded {len(companies)} companies")
    for c in companies[:10]:
        print(f"  {c['company']} | {c['location']} | {c['description'][:60]}")
