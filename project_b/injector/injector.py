"""Deterministic corruption injector for all 12 NYC 311 data-quality problem types.

``inject_batch(df, problem_type, reference, seed, rate)`` returns
``(corrupted_df, ground_truth)`` where ``ground_truth["row_ids"]`` are the row positions
in the returned DataFrame that were injected (for row-level problems).
"""

from __future__ import annotations

import hashlib
from typing import Any

import numpy as np
import pandas as pd
from faker import Faker

from project_b.common import (
    CLOSED_CONTRADICTION_PHRASES,
    CORE_COLUMNS,
    OPEN_CONTRADICTION_PHRASES,
    PROBLEM_TYPES,
    parse_date_series,
    status_bucket,
)

SCHEMA_RENAMES = {
    "complaint_type": "complaint_desc",
    "descriptor": "descriptor_text",
    "incident_zip": "zip_code",
    "created_date": "created_at",
    "closed_date": "closed_at",
    "agency": "agency_code",
    "status": "case_status",
    "resolution_description": "resolution_text",
    "latitude": "lat",
    "longitude": "lon",
}


def _seed_int(*parts: Any) -> int:
    h = hashlib.blake2b(":".join(str(p) for p in parts).encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(h, "big")


def _rng(seed: Any, *parts: Any) -> np.random.Generator:
    return np.random.default_rng(_seed_int(seed, *parts))


def _gt(problem: str, level: str, seed: Any, rate: float, **kw: Any) -> dict[str, Any]:
    out = {
        "problem_type": problem,
        "level": level,
        "seed": str(seed),
        "rate": float(rate),
        "row_ids": [],
        "columns": kw.pop("columns", []),
        "details": {},
    }
    out["details"].update(kw)
    return out


def _take(df: pd.DataFrame, rng: np.random.Generator, k: int, eligible: Any | None = None) -> list[int]:
    n = len(df)
    if eligible is None:
        pool = np.arange(n)
    else:
        pool = np.asarray(list(eligible), dtype=int)
    if len(pool) == 0:
        return []
    k = min(k, len(pool))
    replace = len(pool) < k
    return [int(i) for i in rng.choice(pool, size=k, replace=replace)]


def _iso(dt: pd.Timestamp) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%S.000")


def _copy_df(df: pd.DataFrame) -> pd.DataFrame:
    return df.copy(deep=True).reset_index(drop=True)


def inject_batch(
    df: pd.DataFrame,
    problem_type: str,
    reference: dict[str, Any],
    seed: Any,
    rate: float = 0.01,
    **opts: Any,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Inject one problem type into a clean batch (deterministic for seed + problem)."""
    if problem_type not in PROBLEM_TYPES:
        raise ValueError(f"unknown problem_type: {problem_type}")
    out = _copy_df(df)
    n = len(out)
    rng = _rng(seed, problem_type)
    n_pos = max(1, int(round(n * rate))) if rate > 0 else 0

    if problem_type == "renamed_or_dropped_column":
        candidates = [c for c in CORE_COLUMNS if c in out.columns and c != "unique_key"]
        col = str(rng.choice(candidates))
        action = "rename" if float(rng.random()) < 0.6 else "drop"
        new_name = None
        if action == "rename":
            new_name = SCHEMA_RENAMES.get(col, f"{col}_renamed")
            if new_name in out.columns:
                new_name = f"{new_name}_v2"
            out = out.rename(columns={col: new_name})
        else:
            out = out.drop(columns=[col])
        gt = _gt(problem_type, "batch", seed, rate, action=action, column=col, new_name=new_name, columns=[col])
        return out, gt

    if problem_type == "column_type_change":
        candidates = [c for c in ("latitude", "longitude") if c in out.columns]
        col = opts.get("column") or str(rng.choice(candidates))
        vals = pd.to_numeric(out[col], errors="coerce")
        out[col] = vals.map(lambda v: "" if pd.isna(v) else f"{float(v):.6f}").astype(object)
        gt = _gt(problem_type, "batch", seed, rate, column=col, new_type="string", columns=[col])
        return out, gt

    if problem_type == "date_format_switch":
        col = opts.get("column") or "created_date"
        frac = float(opts.get("switch_fraction", 0.5))
        switch_index = int(n * frac)
        switch_index = max(1, min(n - 1, switch_index)) if n > 1 else 0
        ts = parse_date_series(out[col])
        converted = 0
        for i in range(switch_index, n):
            if pd.notna(ts.iloc[i]):
                out.at[i, col] = ts.iloc[i].strftime("%m/%d/%Y %H:%M")
                converted += 1
        gt = _gt(
            problem_type,
            "batch",
            seed,
            rate,
            column=col,
            switch_index=switch_index,
            n_reformatted=converted,
            columns=[col],
        )
        return out, gt

    if problem_type == "lat_lon_swapped":
        lat = pd.to_numeric(out["latitude"], errors="coerce")
        lon = pd.to_numeric(out["longitude"], errors="coerce")
        eligible = np.where(lat.notna() & lon.notna())[0]
        if len(eligible) == 0:
            return out, _gt(problem_type, "row", seed, rate, columns=["latitude", "longitude"], n_injected=0)
        idx = _take(out, rng, n_pos, eligible)
        out.loc[idx, ["latitude", "longitude"]] = out.loc[idx, ["longitude", "latitude"]].to_numpy()
        out["latitude"] = pd.to_numeric(out["latitude"], errors="coerce")
        out["longitude"] = pd.to_numeric(out["longitude"], errors="coerce")
        gt = _gt(problem_type, "row", seed, rate, columns=["latitude", "longitude"], n_injected=len(idx))
        gt["row_ids"] = idx
        return out, gt

    if problem_type == "exact_duplicates":
        original_n = len(out)
        idx = _take(out, rng, n_pos)
        copies = out.iloc[idx].copy(deep=True)
        out = pd.concat([out, copies], ignore_index=True)
        gt = _gt(problem_type, "row", seed, rate, columns=["all_business_columns"], n_injected=len(copies))
        gt["row_ids"] = list(range(original_n, original_n + len(copies)))
        gt["details"]["source_rows"] = idx
        return out, gt

    if problem_type == "near_duplicates":
        original_n = len(out)
        ts = parse_date_series(out["created_date"])
        eligible = np.where(ts.notna())[0]
        if len(eligible) == 0:
            return out, _gt(problem_type, "row", seed, rate, columns=["created_date", "resolution_description"], n_injected=0)
        idx = _take(out, rng, n_pos, eligible)
        copies = out.iloc[idx].copy(deep=True).reset_index(drop=True)
        shifts = rng.integers(1, 11, size=len(copies))  # always later: the copy is the later duplicate row
        new_created = []
        for j, minutes in enumerate(shifts):
            t = ts.iloc[idx[j]]
            new_created.append(_iso(t + pd.Timedelta(minutes=int(minutes))))
        copies["created_date"] = new_created
        # Alter text slightly for every second copy so both timestamp-only and text-altered near-dups occur.
        changed_text = []
        for j in range(len(copies)):
            if j % 2 == 1:
                old = copies.at[j, "resolution_description"]
                base = "" if pd.isna(old) else str(old)
                copies.at[j, "resolution_description"] = (base + " Follow-up duplicate request.").strip()
                changed_text.append(True)
            else:
                changed_text.append(False)
        out = pd.concat([out, copies], ignore_index=True)
        gt = _gt(
            problem_type,
            "row",
            seed,
            rate,
            columns=["created_date", "resolution_description"],
            n_injected=len(copies),
        )
        gt["row_ids"] = list(range(original_n, original_n + len(copies)))
        gt["details"].update({"source_rows": idx, "minute_shifts": [int(x) for x in shifts], "text_changed": changed_text})
        return out, gt

    if problem_type == "null_spike_agency":
        col = opts.get("column") or str(rng.choice(["incident_zip", "descriptor", "resolution_description"]))
        agency_counts = out["agency"].astype("string").value_counts()
        eligible_agencies = [a for a, c in agency_counts.items() if int(c) >= max(20, int(1.5 * n_pos))]
        if not eligible_agencies:
            eligible_agencies = [str(agency_counts.index[0])]
        agency = opts.get("agency") or str(rng.choice(eligible_agencies))
        agency_rows = np.where(out["agency"].astype("string") == agency)[0]
        idx = _take(out, rng, n_pos, agency_rows)
        out.loc[idx, col] = pd.NA
        gt = _gt(
            problem_type,
            "batch",
            seed,
            rate,
            columns=[col],
            agency=agency,
            n_injected=len(idx),
            injected_row_ids=idx,
        )
        return out, gt

    if problem_type == "closed_before_created":
        created = parse_date_series(out["created_date"])
        closed = parse_date_series(out["closed_date"])
        eligible = np.where(created.notna() & closed.notna())[0]
        if len(eligible) == 0:
            return out, _gt(problem_type, "row", seed, rate, columns=["created_date", "closed_date"], n_injected=0)
        idx = _take(out, rng, n_pos, eligible)
        days = rng.integers(1, 11, size=len(idx))
        for i, d in zip(idx, days):
            out.at[i, "closed_date"] = _iso(created.iloc[i] - pd.Timedelta(days=int(d)))
        gt = _gt(problem_type, "row", seed, rate, columns=["created_date", "closed_date"], n_injected=len(idx))
        gt["row_ids"] = idx
        gt["details"]["days_shifted"] = [int(d) for d in days]
        return out, gt

    if problem_type == "zip_borough_mismatch":
        zmap = reference["zip_to_borough"]
        zip_counts = reference.get("zip_borough_counts", {})
        zips = sorted(zmap)
        by_borough: dict[str, list[str]] = {}
        for z in zips:
            by_borough.setdefault(zmap[z], []).append(z)
        eligible = []
        for i in range(n):
            z = str(out.at[i, "incident_zip"]).strip()
            b = str(out.at[i, "borough"]).strip().upper()
            if z in zmap and zmap[z] == b:
                eligible.append(i)
        if not eligible:
            return out, _gt(problem_type, "row", seed, rate, columns=["incident_zip", "borough"], n_injected=0)
        idx = _take(out, rng, n_pos, eligible)
        old_zips, new_zips = [], []
        for i in idx:
            z0 = str(out.at[i, "incident_zip"]).strip()
            b0 = zmap[z0]
            other_boroughs = [b for b in sorted(by_borough) if b != b0]
            b1 = str(rng.choice(other_boroughs)) if other_boroughs else None
            if b1 is None:
                continue
            candidates = by_borough[b1]
            # Prefer a ZIP that is not already associated with the row's borough.
            z1 = str(rng.choice(candidates))
            out.at[i, "incident_zip"] = z1
            old_zips.append(z0)
            new_zips.append(z1)
        gt = _gt(problem_type, "row", seed, rate, columns=["incident_zip", "borough"], n_injected=len(idx))
        gt["row_ids"] = idx
        gt["details"].update({"old_zips": old_zips, "new_zips": new_zips})
        return out, gt

    if problem_type == "complaint_descriptor_mismatch":
        desc_to_comp = reference["descriptor_to_complaints"]
        pair_counts = reference["pair_counts"]
        min_support = int(reference.get("pair_min_support", 3))
        # Candidate (descriptor, dominant_complaint) pairs grouped by dominant complaint.
        by_comp: dict[str, list[tuple[str, int]]] = {}
        for d, cmap in desc_to_comp.items():
            top_c = max(cmap.items(), key=lambda kv: (kv[1], kv[0]))[0]
            by_comp.setdefault(top_c, []).append((d, int(cmap[top_c])))
        for k in by_comp:
            by_comp[k].sort(key=lambda x: (-x[1], x[0]))
        eligible = []
        for i in range(n):
            c = str(out.at[i, "complaint_type"]).strip()
            d = str(out.at[i, "descriptor"]).strip()
            if c in by_comp and d:
                eligible.append(i)
        if not eligible:
            return out, _gt(problem_type, "row", seed, rate, columns=["complaint_type", "descriptor"], n_injected=0)
        idx = _take(out, rng, n_pos, eligible)
        old_desc, new_desc = [], []
        for i in idx:
            c = str(out.at[i, "complaint_type"]).strip()
            d0 = str(out.at[i, "descriptor"]).strip()
            # choose another complaint type with descriptors
            others = [c2 for c2 in sorted(by_comp) if c2 != c and by_comp[c2]]
            if not others:
                continue
            c2 = str(rng.choice(others))
            # Prefer a well-supported descriptor from c2 never paired with original complaint c.
            cand = [
                d for d, cnt in by_comp[c2]
                if cnt >= 20 and int((pair_counts.get(c) or {}).get(d, 0)) == 0
            ]
            if not cand:
                cand = [
                    d for d, cnt in by_comp[c2]
                    if cnt >= 20 and int((pair_counts.get(c) or {}).get(d, 0)) < min_support
                ]
            if not cand:
                cand = [d for d, _ in by_comp[c2] if int((pair_counts.get(c) or {}).get(d, 0)) < min_support]
            if not cand:
                cand = [d for d, _ in by_comp[c2]]
            d1 = str(rng.choice(cand[:50])) if cand else d0
            out.at[i, "descriptor"] = d1
            old_desc.append(d0)
            new_desc.append(d1)
        gt = _gt(problem_type, "row", seed, rate, columns=["complaint_type", "descriptor"], n_injected=len(idx))
        gt["row_ids"] = idx
        gt["details"].update({"old_descriptors": old_desc, "new_descriptors": new_desc})
        return out, gt

    if problem_type == "resolution_status_contradiction":
        idx = _take(out, rng, n_pos)
        phrases = []
        for i in idx:
            status = out.at[i, "status"]
            if status_bucket(status) == "closed":
                phrase = str(rng.choice(CLOSED_CONTRADICTION_PHRASES))
                text = f"The request is not completed: {phrase}. An inspector still needs to review this case."
            else:
                phrase = str(rng.choice(OPEN_CONTRADICTION_PHRASES))
                text = f"Update: {phrase}. No further action will be taken."
            out.at[i, "resolution_description"] = text
            phrases.append(phrase)
        gt = _gt(problem_type, "row", seed, rate, columns=["status", "resolution_description"], n_injected=len(idx))
        gt["row_ids"] = idx
        gt["details"]["phrases"] = phrases
        return out, gt

    if problem_type == "pii_in_free_text":
        fake = Faker()
        fake.seed_instance(_seed_int(seed, problem_type, "faker"))
        idx = _take(out, rng, n_pos)
        kinds, values, fields = [], [], []
        for j, i in enumerate(idx):
            kind = ["phone", "email", "name"][int(rng.choice([0, 1, 2], p=[0.4, 0.3, 0.3]))]
            field = "resolution_description" if rng.random() < 0.7 else "descriptor"
            if kind == "phone":
                # Faker's phone formats are not guaranteed to match our regex; use explicit NA-style numbers.
                area = int(rng.integers(201, 989))
                exch = int(rng.integers(200, 999))
                line = int(rng.integers(0, 10000))
                value = f"({area}) {exch}-{line:04d}"
                snippet = f" Please call {value} to follow up."
            elif kind == "email":
                first = fake.first_name().lower().replace(" ", "")
                last = fake.last_name().lower().replace(" ", "")
                value = f"{first}.{last}@example.com"
                snippet = f" Email {value} with questions."
            else:
                value = fake.name()
                snippet = f" Please contact {value} at the front desk."
            old = out.at[i, field]
            base = "" if pd.isna(old) else str(old)
            out.at[i, field] = (base + snippet).strip()
            kinds.append(kind)
            values.append(value)
            fields.append(field)
        gt = _gt(problem_type, "row", seed, rate, columns=["descriptor", "resolution_description"], n_injected=len(idx))
        gt["row_ids"] = idx
        gt["details"].update({"kinds": kinds, "values": values, "fields": fields})
        return out, gt

    raise AssertionError("unreachable")


def make_base_batches(clean_eval: pd.DataFrame, n_batches: int = 10, batch_size: int = 5000, seed: str = "eval_v1") -> list[pd.DataFrame]:
    """Deterministically sample non-overlapping clean evaluation batches from the held-out clean pool."""
    need = n_batches * batch_size
    if len(clean_eval) < need:
        raise ValueError(f"not enough clean eval rows: have {len(clean_eval)}, need {need}")
    rng = np.random.default_rng(_seed_int(seed, "base_batches"))
    order = rng.permutation(len(clean_eval))[:need]
    batches = []
    for b in range(n_batches):
        part = clean_eval.iloc[order[b * batch_size : (b + 1) * batch_size]].copy().reset_index(drop=True)
        # Typed clean contract: latitude/longitude numeric; timestamps remain ISO strings.
        for c in ("latitude", "longitude"):
            if c in part.columns:
                part[c] = pd.to_numeric(part[c], errors="coerce")
        batches.append(part)
    return batches
