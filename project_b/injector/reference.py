"""Build reference tables and the clean evaluation/training pool for Project B.

Reference maps are learned from the 70% train split by deterministic DuckDB hash(unique_key);
evaluation batches come only from the held-out 30% split.
"""

from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from project_b.common import (  # noqa: E402
    BOROUGHS,
    CORE_COLUMNS,
    NYC_LAT_MAX,
    NYC_LAT_MIN,
    NYC_LON_MAX,
    NYC_LON_MIN,
    REFERENCE_CACHE,
    RESULTS_DIR,
    has_pii_regex,
    parse_date_series,
    resolution_status_contradiction,
    schema_columns,
    table_source,
)

TRAIN_MOD = 70
PAIR_MIN_SUPPORT = 3
PAIR_MIN_DOMINANCE = 0.10
ZIP_MIN_SUPPORT = 5


def _q(col: str) -> str:
    return '"' + col.replace('"', '""') + '"'


def _src_sql() -> str:
    src = table_source().replace("'", "''")
    if src.lower().endswith(".parquet"):
        return f"read_parquet('{src}')"
    return f"read_csv_auto('{src}', header=true, all_varchar=true, sample_size=-1)"


def _split_expr() -> str:
    # Deterministic row-hash split using DuckDB's hash(); same expression everywhere.
    return f"(hash(unique_key) % 100) < {TRAIN_MOD}"


def _connect():
    import duckdb

    return duckdb.connect()


def _rows(con: Any, sql: str, params: list[Any] | None = None) -> list[dict[str, Any]]:
    cur = con.execute(sql, params or [])
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def _col_profile(series: pd.Series) -> dict[str, Any]:
    s = series.astype("string")
    non_null = s.dropna()
    n = len(s)
    null_rate = float(s.isna().mean()) if n else 0.0
    # infer logical type from a sample
    sample = non_null.head(2000)
    numeric = pd.to_numeric(sample, errors="coerce")
    dt = pd.to_datetime(sample, errors="coerce", format="mixed")
    if len(sample) and numeric.notna().mean() >= 0.95:
        ltype = "numeric"
    elif len(sample) and dt.notna().mean() >= 0.95:
        ltype = "datetime"
    else:
        ltype = "string"
    out: dict[str, Any] = {"logical_type": ltype, "null_rate": null_rate}
    if ltype == "numeric" and len(sample):
        vals = pd.to_numeric(non_null, errors="coerce").dropna().astype(float)
        if len(vals):
            out.update({"mean": float(vals.mean()), "std": float(vals.std() or 0.0), "min": float(vals.min()), "max": float(vals.max())})
    elif ltype == "datetime" and len(sample):
        vals = pd.to_datetime(non_null, errors="coerce", format="mixed").dropna()
        if len(vals):
            out.update({"min": str(vals.min()), "max": str(vals.max())})
    # value sketch for categorical matching
    if len(non_null):
        vc = non_null.value_counts().head(10)
        out["top_values"] = {str(k): int(v) for k, v in vc.items()}
        out["distinct_sample"] = int(non_null.nunique())
        out["mean_length"] = float(non_null.str.len().mean())
    else:
        out["top_values"] = {}
        out["distinct_sample"] = 0
        out["mean_length"] = 0.0
    return out


def build_reference(force: bool = False, verbose: bool = True) -> dict[str, Any]:
    if REFERENCE_CACHE.exists() and not force:
        return json.loads(REFERENCE_CACHE.read_text(encoding="utf-8"))

    import duckdb

    con = _connect()
    src = _src_sql()
    train = _split_expr()
    ref: dict[str, Any] = {"dataset": "NYC 311 2023", "split": "hash(unique_key)%100 < 70 = train", "duckdb_version": duckdb.__version__}
    ref["columns"] = list(CORE_COLUMNS)

    # 1) ZIP -> borough counts on train
    zip_rows = _rows(
        con,
        f"""
        SELECT TRIM(incident_zip) AS zip, UPPER(TRIM(borough)) AS borough, count(*) AS n
        FROM {src}
        WHERE {train} AND NULLIF(TRIM(incident_zip), '') IS NOT NULL AND NULLIF(TRIM(borough), '') IS NOT NULL
        GROUP BY 1, 2
        """,
    )
    zip_counts: dict[str, dict[str, int]] = {}
    for r in zip_rows:
        z = str(r["zip"]).strip()
        b = str(r["borough"]).strip().upper()
        if b in BOROUGHS:
            zip_counts.setdefault(z, {})[b] = int(r["n"])
    zip_to_borough: dict[str, str] = {}
    for z, m in zip_counts.items():
        total = sum(m.values())
        if total >= ZIP_MIN_SUPPORT:
            zip_to_borough[z] = max(m.items(), key=lambda kv: (kv[1], kv[0]))[0]
    ref["zip_to_borough"] = zip_to_borough
    ref["zip_borough_counts"] = zip_counts
    ref["zip_min_support"] = ZIP_MIN_SUPPORT
    if verbose:
        print(f"reference: {len(zip_counts)} ZIPs, {len(zip_to_borough)} with support >= {ZIP_MIN_SUPPORT}", flush=True)

    # 2) Complaint Type <-> Descriptor pair counts on train
    pair_rows = _rows(
        con,
        f"""
        SELECT TRIM(complaint_type) AS complaint_type, TRIM(descriptor) AS descriptor, count(*) AS n
        FROM {src}
        WHERE {train} AND NULLIF(TRIM(complaint_type), '') IS NOT NULL AND NULLIF(TRIM(descriptor), '') IS NOT NULL
        GROUP BY 1, 2
        """,
    )
    pair_counts: dict[str, dict[str, int]] = {}
    desc_to_complaints: dict[str, dict[str, int]] = {}
    complaint_to_descriptors: dict[str, dict[str, int]] = {}
    for r in pair_rows:
        c = str(r["complaint_type"]).strip()
        d = str(r["descriptor"]).strip()
        n = int(r["n"])
        pair_counts.setdefault(c, {})[d] = n
        desc_to_complaints.setdefault(d, {})[c] = n
        complaint_to_descriptors.setdefault(c, {})[d] = n
    ref["complaint_to_descriptors"] = complaint_to_descriptors
    ref["descriptor_to_complaints"] = desc_to_complaints
    ref["pair_counts"] = pair_counts
    ref["pair_min_support"] = PAIR_MIN_SUPPORT
    if verbose:
        print(f"reference: {len(pair_rows):,} complaint-descriptor pairs, {len(complaint_to_descriptors)} complaint types", flush=True)

    # 3) Null-rate baselines by agency on train
    null_cols = ["closed_date", "incident_zip", "descriptor", "resolution_description", "latitude", "longitude", "complaint_type"]
    agency_rows = _rows(
        con,
        f"""
        SELECT COALESCE(NULLIF(TRIM(agency), ''), '(missing)') AS agency, count(*) AS n,
          {", ".join(f"AVG(CASE WHEN NULLIF(TRIM({_q(c)}), '') IS NULL THEN 1.0 ELSE 0.0 END) AS {_q(c)}" for c in null_cols)}
        FROM {src}
        WHERE {train}
        GROUP BY 1
        """,
    )
    agency_null_rates: dict[str, dict[str, float]] = {}
    agency_counts: dict[str, int] = {}
    for r in agency_rows:
        a = str(r["agency"])
        agency_counts[a] = int(r["n"])
        agency_null_rates[a] = {c: float(r[c] or 0.0) for c in null_cols}
    null_exprs = ", ".join(
        f"AVG(CASE WHEN NULLIF(TRIM({_q(c)}), '') IS NULL THEN 1.0 ELSE 0.0 END) AS {_q(c)}"
        for c in null_cols
    )
    global_nulls = _rows(con, f"SELECT {null_exprs} FROM {src} WHERE {train}")[0]
    ref["agency_counts"] = agency_counts
    ref["agency_null_rates"] = agency_null_rates
    ref["global_null_rates"] = {c: float(global_nulls[c] or 0.0) for c in null_cols}
    ref["null_baseline_columns"] = null_cols
    if verbose:
        print(f"reference: {len(agency_counts)} agencies; null baselines built", flush=True)

    # 4) Schema profile from a deterministic train sample (20k rows, all columns)
    try:
        sample_df = con.execute(
            f"SELECT {', '.join(_q(c) for c in CORE_COLUMNS)} FROM {src} WHERE {train} "
            f"ORDER BY hash(unique_key || 'schema_v1') LIMIT 20000"
        ).df()
        ref["schema_profile"] = {c: _col_profile(sample_df[c]) for c in CORE_COLUMNS}
    except Exception as exc:  # noqa: BLE001
        if verbose:
            print("schema profile warning:", exc, flush=True)
        ref["schema_profile"] = {}

    con.close()
    REFERENCE_CACHE.parent.mkdir(parents=True, exist_ok=True)
    # JSON can be a few MB; keep compact separators.
    REFERENCE_CACHE.write_text(json.dumps(ref, ensure_ascii=False, separators=(",", ":"), default=lambda o: float(o) if isinstance(o, (np.floating,)) else int(o) if isinstance(o, (np.integer,)) else str(o)), encoding="utf-8")
    # small tracked summary
    try:
        ref_path_rel = str(REFERENCE_CACHE.relative_to(ROOT))
    except ValueError:
        ref_path_rel = str(REFERENCE_CACHE)
    summary = {
        "duckdb_version": ref["duckdb_version"],
        "zip_count": len(zip_counts),
        "zip_to_borough_supported": len(zip_to_borough),
        "complaint_types": len(complaint_to_descriptors),
        "descriptors": len(desc_to_complaints),
        "complaint_descriptor_pairs": len(pair_rows),
        "agencies": len(agency_counts),
        "columns": len(ref["columns"]),
        "pair_min_support": PAIR_MIN_SUPPORT,
        "zip_min_support": ZIP_MIN_SUPPORT,
        "reference_path": ref_path_rel,
    }
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (RESULTS_DIR / "reference_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    if verbose:
        print("reference cached:", REFERENCE_CACHE, flush=True)
    return ref


def _fetch_candidate_rows(split: str, n: int, seed: str, cols: list[str] | None = None) -> pd.DataFrame:
    """Deterministic pseudo-random sample of candidate rows from train or eval split."""
    con = _connect()
    src = _src_sql()
    sel = ", ".join(_q(c) for c in (cols or CORE_COLUMNS))
    split_cond = _split_expr() if split == "train" else f"NOT ({_split_expr()})"
    df = con.execute(
        f"SELECT {sel} FROM {src} WHERE {split_cond} ORDER BY hash(unique_key || '{seed}') LIMIT {int(n)}"
    ).df()
    con.close()
    return df


def clean_mask(df: pd.DataFrame, ref: dict[str, Any]) -> pd.Series:
    """Boolean mask of rows passing our documented validity rules (used for the clean pool)."""
    ok = pd.Series(True, index=df.index)
    # required identifiers and category basics
    for col in ("unique_key", "created_date", "agency", "complaint_type", "status", "borough", "incident_zip"):
        if col not in df.columns:
            ok &= False
            continue
        vals = df[col].astype("string").str.strip()
        ok &= vals.notna() & vals.ne("")
    # dates
    created = parse_date_series(df["created_date"])
    closed = parse_date_series(df["closed_date"])
    ok &= created.notna()
    ok &= created.dt.year.eq(2023)
    has_closed = df["closed_date"].astype("string").fillna("").str.strip().ne("")
    ok &= ~has_closed | (closed.notna() & (closed >= created))
    # coordinates: missing is allowed; present must parse and be inside NYC bounds
    lat = pd.to_numeric(df["latitude"], errors="coerce")
    lon = pd.to_numeric(df["longitude"], errors="coerce")
    lat_present = df["latitude"].astype("string").fillna("").str.strip().ne("")
    lon_present = df["longitude"].astype("string").fillna("").str.strip().ne("")
    ok &= ~lat_present | (lat.notna() & lat.between(NYC_LAT_MIN, NYC_LAT_MAX))
    ok &= ~lon_present | (lon.notna() & lon.between(NYC_LON_MIN, NYC_LON_MAX))
    # ZIP -> borough reference lookup
    zmap = ref["zip_to_borough"]
    zip_norm = df["incident_zip"].astype("string").str.strip()
    borough_norm = df["borough"].astype("string").str.strip().str.upper()
    ok &= borough_norm.isin(BOROUGHS)
    mapped = zip_norm.map(lambda z: zmap.get(str(z)) if pd.notna(z) else None)
    ok &= mapped.notna() & (mapped == borough_norm)
    # complaint-descriptor legal pair: observed >= threshold and a meaningful share of the
    # descriptor's complaint-type distribution (so clean rows are not ambiguity outliers).
    pairs = ref["pair_counts"]
    desc_map = ref["descriptor_to_complaints"]
    valid_pair = []
    for c, d in zip(df["complaint_type"].astype("string"), df["descriptor"].astype("string")):
        if pd.isna(c) or pd.isna(d):
            valid_pair.append(False)
            continue
        c_s, d_s = str(c).strip(), str(d).strip()
        n = int((pairs.get(c_s) or {}).get(d_s, 0))
        cmap = desc_map.get(d_s) or {}
        total = sum(cmap.values())
        share = (n / total) if total else 0.0
        valid_pair.append(n >= PAIR_MIN_SUPPORT and share >= PAIR_MIN_DOMINANCE)
    ok &= pd.Series(valid_pair, index=df.index)
    # status vs resolution phrase rules
    contradiction = [
        resolution_status_contradiction(s, r) is not None
        for s, r in zip(df["status"], df["resolution_description"])
    ]
    ok &= ~pd.Series(contradiction, index=df.index)
    # PII regex in free text
    pii = []
    for d, r in zip(df["descriptor"], df["resolution_description"]):
        he, hp = has_pii_regex(d)
        he2, hp2 = has_pii_regex(r)
        pii.append(he or hp or he2 or hp2)
    ok &= ~pd.Series(pii, index=df.index)
    return ok


def build_clean_samples(ref: dict[str, Any], eval_n: int = 240_000, train_n: int = 80_000, seed: str = "v1", verbose: bool = True) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """Return (clean_eval_pool, clean_train_pool, summary)."""
    eval_cand = _fetch_candidate_rows("eval", eval_n, f"{seed}_eval")
    mask = clean_mask(eval_cand, ref)
    eval_clean = eval_cand.loc[mask].reset_index(drop=True)
    train_cand = _fetch_candidate_rows("train", train_n, f"{seed}_train")
    tmask = clean_mask(train_cand, ref)
    train_clean = train_cand.loc[tmask].reset_index(drop=True)
    # Clean pool must not contain exact duplicate business rows.
    bcols = [c for c in CORE_COLUMNS if c != "unique_key" and c in eval_clean.columns]
    eval_clean = eval_clean.drop_duplicates(subset=bcols, keep="first").reset_index(drop=True)
    train_clean = train_clean.drop_duplicates(subset=bcols, keep="first").reset_index(drop=True)
    summary = {
        "eval_candidates": int(len(eval_cand)),
        "eval_clean_rows": int(len(eval_clean)),
        "eval_clean_rate": float(mask.mean()) if len(mask) else 0.0,
        "train_candidates": int(len(train_cand)),
        "train_clean_rows": int(len(train_clean)),
        "train_clean_rate": float(tmask.mean()) if len(tmask) else 0.0,
        "split_rule": ref["split"],
        "pair_min_support": PAIR_MIN_SUPPORT,
        "pair_min_dominance": PAIR_MIN_DOMINANCE,
        "zip_min_support": ZIP_MIN_SUPPORT,
    }
    if verbose:
        print(f"clean samples: eval {len(eval_clean):,}/{len(eval_cand):,} ({summary['eval_clean_rate']:.1%}); train {len(train_clean):,}/{len(train_cand):,} ({summary['train_clean_rate']:.1%})", flush=True)
    return eval_clean, train_clean, summary


def main(argv: list[str] | None = None) -> int:
    import argparse

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--force", action="store_true")
    args = p.parse_args(argv)
    ref = build_reference(force=args.force)
    eval_clean, train_clean, summary = build_clean_samples(ref)
    summary["clean_pool_path_eval"] = "in-memory (sampled from held-out split)"
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (RESULTS_DIR / "clean_pool_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"wrote {RESULTS_DIR / 'clean_pool_summary.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
