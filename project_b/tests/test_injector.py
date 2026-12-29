"""Fast tests for the 12-type deterministic injector (synthetic fixtures, no real data needed)."""

from __future__ import annotations

import pandas as pd
import pytest

from project_b.common import (
    CORE_COLUMNS,
    PROBLEM_TYPES,
    has_pii_regex,
    parse_date_series,
    resolution_status_contradiction,
)
from project_b.injector.injector import inject_batch
from project_b.tests.helpers import make_synthetic


def _clean() -> tuple[pd.DataFrame, dict]:
    df, ref = make_synthetic(480)
    df["latitude"] = pd.to_numeric(df["latitude"])
    df["longitude"] = pd.to_numeric(df["longitude"])
    return df, ref


def test_every_problem_type_is_deterministic_and_records_ground_truth() -> None:
    df, ref = _clean()
    for problem in PROBLEM_TYPES:
        a, ga = inject_batch(df, problem, ref, seed="s1", rate=0.1)
        b, gb = inject_batch(df, problem, ref, seed="s1", rate=0.1)
        assert a.equals(b), f"{problem} not deterministic"
        assert ga["row_ids"] == gb["row_ids"]
        assert ga["problem_type"] == problem
        assert ga["level"] in ("row", "batch")
        assert ga["n_injected"] >= 1 if "n_injected" in ga else True
        if problem in ("renamed_or_dropped_column", "column_type_change", "date_format_switch", "null_spike_agency"):
            assert ga["level"] == "batch"
        else:
            assert ga["level"] == "row"
            assert len(ga["row_ids"]) >= 1
            assert max(ga["row_ids"]) < len(a)


def test_injection_effects_are_present() -> None:
    df, ref = _clean()
    # 1 schema
    a, gt = inject_batch(df, "renamed_or_dropped_column", ref, seed="s2", rate=0.1)
    assert set(a.columns) != set(df.columns)
    assert gt["details"]["action"] in ("rename", "drop")

    # 2 type change
    a, gt = inject_batch(df, "column_type_change", ref, seed="s2", rate=0.1)
    assert not pd.api.types.is_numeric_dtype(a[gt["details"]["column"]])

    # 3 date format switch
    a, gt = inject_batch(df, "date_format_switch", ref, seed="s2", rate=0.1)
    bad = a["created_date"].astype(str).str.match(r"^\d{4}-\d{2}-\d{2}")
    assert (~bad).sum() > 0

    # 4 swapped coordinates
    a, gt = inject_batch(df, "lat_lon_swapped", ref, seed="s2", rate=0.1)
    assert len(gt["row_ids"]) > 0
    for i in gt["row_ids"]:
        assert not (40.477 <= float(a.at[i, "latitude"]) <= 40.917)

    # 5 exact duplicates
    a, gt = inject_batch(df, "exact_duplicates", ref, seed="s2", rate=0.1)
    assert len(a) == len(df) + len(gt["row_ids"])
    business = [c for c in CORE_COLUMNS if c != "unique_key"]
    assert a.duplicated(subset=business, keep="first").sum() >= len(gt["row_ids"])

    # 6 near duplicates
    a, gt = inject_batch(df, "near_duplicates", ref, seed="s2", rate=0.1)
    assert len(a) == len(df) + len(gt["row_ids"])

    # 7 null spike
    a, gt = inject_batch(df, "null_spike_agency", ref, seed="s2", rate=0.1)
    inject_ids = gt["details"]["injected_row_ids"]
    assert len(inject_ids) > 0
    assert a.loc[inject_ids, gt["columns"][0]].isna().all()

    # 8 closed before created
    a, gt = inject_batch(df, "closed_before_created", ref, seed="s2", rate=0.1)
    created = parse_date_series(a["created_date"])
    closed = parse_date_series(a["closed_date"])
    for i in gt["row_ids"]:
        assert closed.iloc[i] < created.iloc[i]

    # 9 zip/borough mismatch
    a, gt = inject_batch(df, "zip_borough_mismatch", ref, seed="s2", rate=0.1)
    for i in gt["row_ids"]:
        z = str(a.at[i, "incident_zip"])
        assert ref["zip_to_borough"][z] != str(a.at[i, "borough"]).upper()

    # 10 complaint/descriptor mismatch
    a, gt = inject_batch(df, "complaint_descriptor_mismatch", ref, seed="s2", rate=0.1)
    for i in gt["row_ids"]:
        c = str(a.at[i, "complaint_type"])
        d = str(a.at[i, "descriptor"])
        assert (ref["pair_counts"].get(c) or {}).get(d, 0) < ref["pair_min_support"]

    # 11 status/resolution contradiction
    a, gt = inject_batch(df, "resolution_status_contradiction", ref, seed="s2", rate=0.1)
    for i in gt["row_ids"]:
        assert resolution_status_contradiction(a.at[i, "status"], a.at[i, "resolution_description"]) is not None

    # 12 PII
    a, gt = inject_batch(df, "pii_in_free_text", ref, seed="s2", rate=0.1)
    injected_has_pii = 0
    for i in gt["row_ids"]:
        he, hp = has_pii_regex(a.at[i, "descriptor"])
        he2, hp2 = has_pii_regex(a.at[i, "resolution_description"])
        if he or hp or he2 or hp2:
            injected_has_pii += 1
    # names may not match regex; phone+email injections must produce regex hits
    assert injected_has_pii >= 1
