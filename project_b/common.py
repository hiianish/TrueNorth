"""Shared constants and small helpers for Project B (NYC 311 data quality)."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RAW_CSV = ROOT / "project_b/data/raw/nyc311_2023.csv"
PARQUET = ROOT / "project_b/data/cache/nyc311_2023.parquet"
REFERENCE_CACHE = ROOT / "project_b/data/cache/reference_maps.json"
RESULTS_DIR = ROOT / "project_b/results"

DATASET_ID = "erm2-nwe9"

# The 12 corruption / quality problems from the assignment.
PROBLEM_TYPES: list[str] = [
    "renamed_or_dropped_column",
    "column_type_change",
    "date_format_switch",
    "lat_lon_swapped",
    "exact_duplicates",
    "near_duplicates",
    "null_spike_agency",
    "closed_before_created",
    "zip_borough_mismatch",
    "complaint_descriptor_mismatch",
    "resolution_status_contradiction",
    "pii_in_free_text",
]

# Problems scored at batch/column level per the PRD; the rest are row-level.
BATCH_LEVEL_PROBLEMS = {
    "renamed_or_dropped_column",
    "column_type_change",
    "date_format_switch",
    "null_spike_agency",
}

# Columns used for quality checks, clean-pool filtering and injection.
CORE_COLUMNS: list[str] = [
    "unique_key",
    "created_date",
    "closed_date",
    "agency",
    "agency_name",
    "complaint_type",
    "descriptor",
    "descriptor_2",
    "incident_zip",
    "city",
    "status",
    "resolution_description",
    "borough",
    "latitude",
    "longitude",
    "open_data_channel_type",
]

DATE_COLUMNS = ["created_date", "closed_date", "resolution_action_updated_date", "due_date"]
NUMERIC_COLUMNS = ["latitude", "longitude", "council_district", "community_board", "police_precinct"]

NYC_LAT_MIN, NYC_LAT_MAX = 40.477, 40.917
NYC_LON_MIN, NYC_LON_MAX = -74.259, -73.700

BOROUGHS = {"MANHATTAN", "BROOKLYN", "QUEENS", "BRONX", "STATEN ISLAND"}

ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2})?")
SLASH_DATE_RE = re.compile(r"^\d{1,2}/\d{1,2}/\d{4}")
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PHONE_RE = re.compile(r"(?<!\d)(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}(?!\d)")

# Contradiction phrase rules for Status vs Resolution Description.
CLOSED_STATUS_TOKENS = ("closed", "completed", "resolved")
CLOSED_CONTRADICTION_PHRASES = (
    "still open",
    "remains open",
    "not resolved",
    "has not been resolved",
    "pending investigation",
    "will investigate",
    "will inspect",
    "will be inspected",
    "no action has been taken",
    "will revisit",
)
OPEN_CONTRADICTION_PHRASES = (
    "has been resolved",
    "issue resolved",
    "was resolved",
    "condition corrected",
    "investigated and corrected",
    "no further action is needed",
    "completed and closed",
    "has been closed",
    "was closed",
)


def split_for_key(unique_key: Any) -> str:
    """Deterministic 70/30 reference/eval split keyed by row hash (no row leakage)."""
    digest = hashlib.blake2b(str(unique_key).encode("utf-8"), digest_size=8).digest()
    return "train" if int.from_bytes(digest, "big") % 100 < 70 else "eval"


def split_mask(keys: Any) -> list[str]:
    return [split_for_key(k) for k in keys]


def parse_date_series(series: Any) -> Any:
    import pandas as pd

    return pd.to_datetime(series, errors="coerce", format="mixed")


def is_iso_date(value: Any) -> bool:
    return isinstance(value, str) and bool(ISO_DATE_RE.match(value.strip()))


def is_slash_date(value: Any) -> bool:
    return isinstance(value, str) and bool(SLASH_DATE_RE.match(value.strip()))


def coords_in_nyc(lat: float, lon: float) -> bool:
    return NYC_LAT_MIN <= lat <= NYC_LAT_MAX and NYC_LON_MIN <= lon <= NYC_LON_MAX


def status_bucket(status: Any) -> str:
    s = str(status or "").strip().lower()
    if any(tok in s for tok in CLOSED_STATUS_TOKENS):
        return "closed"
    return "open"


def resolution_status_contradiction(status: Any, resolution: Any) -> str | None:
    """Return the matched contradiction phrase, or None."""
    text = str(resolution or "").lower()
    if not text.strip():
        return None
    phrases = CLOSED_CONTRADICTION_PHRASES if status_bucket(status) == "closed" else OPEN_CONTRADICTION_PHRASES
    for phrase in phrases:
        if phrase in text:
            return phrase
    return None


def has_pii_regex(text: Any) -> tuple[bool, bool]:
    """Return (has_email, has_phone) in free text."""
    s = str(text or "")
    return bool(EMAIL_RE.search(s)), bool(PHONE_RE.search(s))


def schema_columns() -> list[str]:
    """All source columns recorded in the download manifest (fallback: CORE_COLUMNS)."""
    import json

    manifest = RESULTS_DIR / "raw_dataset_manifest.json"
    if manifest.exists():
        try:
            return json.loads(manifest.read_text(encoding="utf-8")).get("columns") or list(CORE_COLUMNS)
        except Exception:
            pass
    return list(CORE_COLUMNS)


def table_source() -> str:
    return str(PARQUET) if PARQUET.exists() else str(RAW_CSV)
