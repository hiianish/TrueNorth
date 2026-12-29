"""Profile the raw 2023 NYC 311 dataset and write real-quality-issue counts/examples.

Outputs:
  project_b/results/raw_profile.json
  project_b/results/raw_profile.md
"""

from __future__ import annotations

import io
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from project_b.common import (  # noqa: E402
    CLOSED_CONTRADICTION_PHRASES,
    CORE_COLUMNS,
    OPEN_CONTRADICTION_PHRASES,
    PARQUET,
    RAW_CSV,
    RESULTS_DIR,
    schema_columns,
    table_source,
)

OUT_JSON = RESULTS_DIR / "raw_profile.json"
OUT_MD = RESULTS_DIR / "raw_profile.md"


def _quote(col: str) -> str:
    return '"' + col.replace('"', '""') + '"'


def _src_sql() -> str:
    src = table_source().replace("'", "''")
    if src.lower().endswith(".parquet"):
        return f"read_parquet('{src}')"
    return f"read_csv_auto('{src}', header=true, all_varchar=true, sample_size=-1)"


def _rows(con: Any, sql: str, params: list[Any] | None = None) -> list[dict[str, Any]]:
    cur = con.execute(sql, params or [])
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def _example_rows(con: Any, where: str, cols: list[str], limit: int = 5) -> list[dict[str, Any]]:
    select_cols = ", ".join(_quote(c) for c in cols)
    rows = _rows(con, f"SELECT {select_cols} FROM {_src_sql()} WHERE {where} LIMIT {limit}")
    out = []
    for r in rows:
        out.append({k: (str(v)[:300] if v is not None else None) for k, v in r.items()})
    return out


def _issue(
    issue_id: str,
    title: str,
    count: int,
    total: int,
    method: str,
    columns: list[str],
    examples: list[dict[str, Any]],
    *,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    item = {
        "id": issue_id,
        "title": title,
        "count": int(count),
        "rate": (float(count) / total) if total else 0.0,
        "method": method,
        "columns": columns,
        "examples": examples,
    }
    if extra:
        item.update(extra)
    return item


def run_profile() -> dict[str, Any]:
    import duckdb

    con = duckdb.connect()
    src = _src_sql()
    total = int(con.execute(f"SELECT count(*) FROM {src}").fetchone()[0])
    manifest = RESULTS_DIR / "raw_dataset_manifest.json"
    columns = schema_columns()
    if manifest.exists():
        try:
            columns = json.loads(manifest.read_text(encoding="utf-8")).get("columns") or columns
        except Exception:
            pass
    # Confirm columns actually present in the table.
    desc = con.execute(f"DESCRIBE SELECT * FROM {src}").fetchall()
    present_cols = [r[0] for r in desc]
    columns = [c for c in columns if c in present_cols] or present_cols

    # --- Missingness across every column --------------------------------------
    null_exprs = ", ".join(
        f"SUM(CASE WHEN NULLIF(TRIM(CAST({_quote(c)} AS VARCHAR)), '') IS NULL THEN 1 ELSE 0 END) AS {_quote(c)}"
        for c in columns
    )
    null_row = _rows(con, f"SELECT {null_exprs} FROM {src}")[0]
    missingness = {
        c: {"null_count": int(null_row[c] or 0), "null_rate": (int(null_row[c] or 0) / total) if total else 0.0}
        for c in columns
    }

    # --- Cardinalities for key columns ----------------------------------------
    key_cols = [c for c in ["agency", "complaint_type", "descriptor", "status", "borough", "incident_zip", "city", "open_data_channel_type"] if c in columns]
    card_exprs = ", ".join(f"COUNT(DISTINCT {_quote(c)}) AS {_quote(c)}" for c in key_cols)
    card_row = _rows(con, f"SELECT {card_exprs} FROM {src}")[0]
    cardinality = {c: int(card_row[c] or 0) for c in key_cols}

    issues: list[dict[str, Any]] = []

    # --- Exact duplicates on business columns (excluding unique_key and geo point / computed regions) ---
    business_cols = [c for c in CORE_COLUMNS if c != "unique_key" and c in columns]
    hash_expr = "md5(concat_ws('§', " + ", ".join(f"COALESCE(CAST({_quote(c)} AS VARCHAR), '\\N')" for c in business_cols) + "))"
    dup = _rows(
        con,
        f"""
        WITH h AS (SELECT {hash_expr} AS h FROM {src})
        SELECT COALESCE(SUM(c - 1), 0) AS extra_rows, COUNT(*) FILTER (WHERE c > 1) AS dup_groups
        FROM (SELECT h, count(*) AS c FROM h GROUP BY h HAVING count(*) > 1)
        """,
    )[0]
    dup_examples = _rows(
        con,
        f"""
        WITH h AS (
          SELECT {hash_expr} AS h, * FROM {src}
        ),
        d AS (SELECT h FROM h GROUP BY h HAVING count(*) > 1 LIMIT 3)
        SELECT {", ".join(_quote(c) for c in ["unique_key", "created_date", "agency", "complaint_type", "descriptor", "incident_zip", "status"])}
        FROM h JOIN d USING (h) LIMIT 6
        """,
    )
    issues.append(
        _issue(
            "exact_duplicates",
            "Exact duplicate business rows (all core columns except unique_key)",
            int(dup["extra_rows"]),
            total,
            "MD5 over 15 core business columns excluding unique_key (hash includes nulls as a sentinel)",
            business_cols,
            [{k: (str(v)[:300] if v is not None else None) for k, v in r.items()} for r in dup_examples],
            extra={"duplicate_groups": int(dup["dup_groups"])},
        )
    )

    # --- Dates ----------------------------------------------------------------
    created_bad = int(con.execute(f"SELECT count(*) FROM {src} WHERE TRY_CAST(created_date AS TIMESTAMP) IS NULL").fetchone()[0])
    closed_bad = int(con.execute(f"SELECT count(*) FROM {src} WHERE closed_date IS NOT NULL AND TRIM(closed_date) <> '' AND TRY_CAST(closed_date AS TIMESTAMP) IS NULL").fetchone()[0])
    created_non_iso = int(con.execute(f"SELECT count(*) FROM {src} WHERE regexp_matches(COALESCE(created_date, ''), '^\\d{{4}}-\\d{{2}}-\\d{{2}}') = false").fetchone()[0])
    closed_non_iso = int(con.execute(f"SELECT count(*) FROM {src} WHERE closed_date IS NOT NULL AND TRIM(closed_date) <> '' AND regexp_matches(COALESCE(closed_date, ''), '^\\d{{4}}-\\d{{2}}-\\d{{2}}') = false").fetchone()[0])
    reversed_dates = int(
        con.execute(
            f"SELECT count(*) FROM {src} WHERE TRY_CAST(created_date AS TIMESTAMP) IS NOT NULL "
            f"AND TRY_CAST(closed_date AS TIMESTAMP) IS NOT NULL AND TRY_CAST(closed_date AS TIMESTAMP) < TRY_CAST(created_date AS TIMESTAMP)"
        ).fetchone()[0]
    )
    issues.append(
        _issue(
            "invalid_created_date",
            "Unparseable or missing created_date",
            created_bad,
            total,
            "TRY_CAST(created_date AS TIMESTAMP) IS NULL",
            ["created_date"],
            _example_rows(con, "TRY_CAST(created_date AS TIMESTAMP) IS NULL", ["unique_key", "created_date", "agency"]),
        )
    )
    issues.append(
        _issue(
            "invalid_closed_date",
            "Unparseable non-empty closed_date",
            closed_bad,
            total,
            "TRY_CAST(closed_date AS TIMESTAMP) IS NULL for non-empty closed_date",
            ["closed_date"],
            _example_rows(con, "closed_date IS NOT NULL AND TRIM(closed_date) <> '' AND TRY_CAST(closed_date AS TIMESTAMP) IS NULL", ["unique_key", "created_date", "closed_date", "status"]),
        )
    )
    issues.append(
        _issue(
            "mixed_date_formats",
            "Date strings not in ISO YYYY-MM-DD form",
            created_non_iso + closed_non_iso,
            total * 2,
            "regexp_matches(col, '^\\d{4}-\\d{2}-\\d{2}') = false over created_date and closed_date",
            ["created_date", "closed_date"],
            _example_rows(con, "regexp_matches(COALESCE(created_date, ''), '^\\d{4}-\\d{2}-\\d{2}') = false", ["unique_key", "created_date", "closed_date"]),
            extra={"created_date_count": created_non_iso, "closed_date_count": closed_non_iso},
        )
    )
    issues.append(
        _issue(
            "closed_before_created",
            "Closed date earlier than created date",
            reversed_dates,
            total,
            "closed_date < created_date after timestamp parsing",
            ["created_date", "closed_date", "agency", "complaint_type"],
            _example_rows(con, "TRY_CAST(created_date AS TIMESTAMP) IS NOT NULL AND TRY_CAST(closed_date AS TIMESTAMP) IS NOT NULL AND TRY_CAST(closed_date AS TIMESTAMP) < TRY_CAST(created_date AS TIMESTAMP)", ["unique_key", "created_date", "closed_date", "agency", "status", "complaint_type"]),
        )
    )

    # --- Coordinates ----------------------------------------------------------
    lat_parse_bad = int(con.execute(f"SELECT count(*) FROM {src} WHERE latitude IS NOT NULL AND TRIM(latitude) <> '' AND TRY_CAST(latitude AS DOUBLE) IS NULL").fetchone()[0])
    lon_parse_bad = int(con.execute(f"SELECT count(*) FROM {src} WHERE longitude IS NOT NULL AND TRIM(longitude) <> '' AND TRY_CAST(longitude AS DOUBLE) IS NULL").fetchone()[0])
    missing_coords = int(con.execute(f"SELECT count(*) FROM {src} WHERE NULLIF(TRIM(latitude), '') IS NULL OR NULLIF(TRIM(longitude), '') IS NULL").fetchone()[0])
    out_of_bounds = int(
        con.execute(
            f"SELECT count(*) FROM {src} WHERE TRY_CAST(latitude AS DOUBLE) IS NOT NULL AND TRY_CAST(longitude AS DOUBLE) IS NOT NULL "
            f"AND (TRY_CAST(latitude AS DOUBLE) < 40.477 OR TRY_CAST(latitude AS DOUBLE) > 40.917 "
            f"OR TRY_CAST(longitude AS DOUBLE) < -74.259 OR TRY_CAST(longitude AS DOUBLE) > -73.700)"
        ).fetchone()[0]
    )
    zero_coords = int(
        con.execute(f"SELECT count(*) FROM {src} WHERE TRY_CAST(latitude AS DOUBLE) = 0 OR TRY_CAST(longitude AS DOUBLE) = 0").fetchone()[0]
    )
    swapped_coords = int(
        con.execute(
            f"SELECT count(*) FROM {src} WHERE TRY_CAST(latitude AS DOUBLE) BETWEEN -75 AND -73 AND TRY_CAST(longitude AS DOUBLE) BETWEEN 40 AND 42"
        ).fetchone()[0]
    )
    issues.append(
        _issue(
            "missing_coordinates",
            "Missing latitude or longitude",
            missing_coords,
            total,
            "latitude or longitude is null/empty",
            ["latitude", "longitude"],
            _example_rows(con, "NULLIF(TRIM(latitude), '') IS NULL OR NULLIF(TRIM(longitude), '') IS NULL", ["unique_key", "agency", "complaint_type", "incident_zip", "latitude", "longitude"]),
            extra={"latitude_parse_failures": lat_parse_bad, "longitude_parse_failures": lon_parse_bad},
        )
    )
    issues.append(
        _issue(
            "coordinates_out_of_nyc_bounds",
            "Latitude/longitude outside NYC bounding box",
            out_of_bounds,
            total,
            "lat not in [40.477, 40.917] or lon not in [-74.259, -73.700]",
            ["latitude", "longitude"],
            _example_rows(con, "TRY_CAST(latitude AS DOUBLE) IS NOT NULL AND TRY_CAST(longitude AS DOUBLE) IS NOT NULL AND (TRY_CAST(latitude AS DOUBLE) < 40.477 OR TRY_CAST(latitude AS DOUBLE) > 40.917 OR TRY_CAST(longitude AS DOUBLE) < -74.259 OR TRY_CAST(longitude AS DOUBLE) > -73.700)", ["unique_key", "agency", "complaint_type", "latitude", "longitude"]),
            extra={"zero_coordinates": zero_coords, "swapped_lat_lon_count": swapped_coords},
        )
    )

    # --- ZIP vs borough (consensus map built from the whole year for profiling only) ---
    zip_map_rows = _rows(
        con,
        f"""
        SELECT incident_zip, borough, count(*) AS c
        FROM {src}
        WHERE NULLIF(TRIM(incident_zip), '') IS NOT NULL AND NULLIF(TRIM(borough), '') IS NOT NULL
        GROUP BY 1, 2
        """,
    )
    zip_counts: dict[str, list[tuple[str, int]]] = {}
    for r in zip_map_rows:
        zip_counts.setdefault(str(r["incident_zip"]).strip(), []).append((str(r["borough"]).strip(), int(r["c"])))
    majority = {}
    for z, vals in zip_counts.items():
        vals.sort(key=lambda x: (-x[1], x[0]))
        if vals[0][1] >= 5:
            majority[z] = vals[0][0]
    issues.append(
        {
            "id": "zip_borough_mismatch",
            "title": "ZIP inconsistent with the ZIP's majority borough",
            "count": None,
            "rate": None,
            "method": "Majority borough per incident_zip (>=5 rows) over the full year; compare each row's borough",
            "columns": ["incident_zip", "borough"],
            "examples": [],
            "note": "Exact mismatch count computed below via SQL join against the majority map.",
        }
    )
    # Materialize majority map in DuckDB for exact mismatch count/examples.
    if majority:
        con.execute("CREATE TEMP TABLE zip_majority (incident_zip VARCHAR, majority_borough VARCHAR)")
        con.executemany("INSERT INTO zip_majority VALUES (?, ?)", [(z, b) for z, b in majority.items()])
        mismatch_where = (
            f"{src} t JOIN zip_majority m ON TRIM(t.incident_zip) = m.incident_zip "
            "WHERE NULLIF(TRIM(t.borough), '') IS NOT NULL AND UPPER(TRIM(t.borough)) <> UPPER(TRIM(m.majority_borough))"
        )
        mismatch_count = int(con.execute(f"SELECT count(*) FROM {mismatch_where}").fetchone()[0])
        mismatch_examples = _rows(
            con,
            f"SELECT t.unique_key, t.incident_zip, t.borough, m.majority_borough, t.agency, t.complaint_type "
            f"FROM {mismatch_where} LIMIT 5",
        )
        issues[-1]["count"] = mismatch_count
        issues[-1]["rate"] = mismatch_count / total if total else 0.0
        issues[-1]["examples"] = [{k: str(v)[:300] for k, v in r.items()} for r in mismatch_examples]
        issues[-1]["zips_in_map"] = len(majority)
    else:
        issues[-1].update({"count": 0, "rate": 0.0, "zips_in_map": 0})

    # --- Complaint Type vs Descriptor ----------------------------------------
    pair_rows = _rows(
        con,
        f"""
        SELECT complaint_type, descriptor, count(*) AS c
        FROM {src}
        WHERE NULLIF(TRIM(complaint_type), '') IS NOT NULL AND NULLIF(TRIM(descriptor), '') IS NOT NULL
        GROUP BY 1, 2
        """,
    )
    desc_to_complaints: dict[str, dict[str, int]] = {}
    complaint_to_descs: dict[str, int] = {}
    total_described = 0
    for r in pair_rows:
        d = str(r["descriptor"]).strip()
        c = str(r["complaint_type"]).strip()
        n = int(r["c"])
        total_described += n
        desc_to_complaints.setdefault(d, {})[c] = n
        complaint_to_descs[c] = complaint_to_descs.get(c, 0) + 1
    ambiguous_desc = {d: v for d, v in desc_to_complaints.items() if len(v) > 1}
    # rows whose (complaint_type, descriptor) pair is not the modal complaint for that descriptor
    nonmodal_rows = 0
    for d, v in desc_to_complaints.items():
        top_count = max(v.values())
        nonmodal_rows += sum(cnt for cnt in v.values() if cnt < top_count)
    # cheap examples: pair with descriptor having multiple complaint types
    multi_desc = sorted(ambiguous_desc, key=lambda d: -len(ambiguous_desc[d]))[:5]
    cd_examples = []
    for d in multi_desc[:3]:
        ex = _rows(
            con,
            f"SELECT unique_key, complaint_type, descriptor, agency, created_date FROM {src} WHERE TRIM(descriptor) = ? LIMIT 2",
            [d],
        )
        cd_examples.extend([{k: (str(v)[:200] if v is not None else None) for k, v in r.items()} for r in ex])
    issues.append(
        _issue(
            "complaint_descriptor_mismatch",
            "Descriptors shared across multiple Complaint Types / non-modal Complaint Type for a Descriptor",
            nonmodal_rows,
            total_described,
            "Group (complaint_type, descriptor); descriptors with >1 complaint type; count rows not using the descriptor's modal complaint type",
            ["complaint_type", "descriptor"],
            cd_examples,
            extra={
                "descriptors_with_multiple_complaint_types": len(ambiguous_desc),
                "distinct_pairs": len(pair_rows),
                "distinct_complaints": len(complaint_to_descs),
            },
        )
    )

    # --- Status vs Resolution contradiction -----------------------------------
    closed_phrases = " OR ".join(f"lower(COALESCE(resolution_description,'')) LIKE '%{p}%'" for p in CLOSED_CONTRADICTION_PHRASES)
    open_phrases = " OR ".join(f"lower(COALESCE(resolution_description,'')) LIKE '%{p}%'" for p in OPEN_CONTRADICTION_PHRASES)
    closed_status = "lower(COALESCE(status,'')) LIKE '%closed%' OR lower(COALESCE(status,'')) LIKE '%resolved%' OR lower(COALESCE(status,'')) LIKE '%completed%'"
    contradiction_where = (
        f"NULLIF(TRIM(resolution_description), '') IS NOT NULL AND ("
        f"(({closed_status}) AND ({closed_phrases})) OR "
        f"(NOT ({closed_status}) AND ({open_phrases})))"
    )
    contradiction_count = int(con.execute(f"SELECT count(*) FROM {src} WHERE {contradiction_where}").fetchone()[0])
    issues.append(
        _issue(
            "resolution_status_contradiction",
            "Resolution Description contradicts Status",
            contradiction_count,
            total,
            "Status closed/resolved/completed + open-sounding resolution phrase, or open status + resolved/completed phrase",
            ["status", "resolution_description"],
            _example_rows(con, contradiction_where, ["unique_key", "agency", "status", "resolution_description"]),
        )
    )

    # --- PII-like patterns in free text --------------------------------------
    email_where = "regexp_matches(COALESCE(descriptor,'') || ' ' || COALESCE(resolution_description,''), '[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}')"
    phone_where = "regexp_matches(COALESCE(descriptor,'') || ' ' || COALESCE(resolution_description,''), '\\(?\\d{3}\\)?[-. ]?\\d{3}[-. ]?\\d{4}')"
    email_count = int(con.execute(f"SELECT count(*) FROM {src} WHERE {email_where}").fetchone()[0])
    phone_count = int(con.execute(f"SELECT count(*) FROM {src} WHERE {phone_where}").fetchone()[0])
    pii_count = int(con.execute(f"SELECT count(*) FROM {src} WHERE ({email_where}) OR ({phone_where})").fetchone()[0])
    issues.append(
        _issue(
            "pii_in_free_text",
            "Phone numbers or emails in Descriptor / Resolution Description",
            pii_count,
            total,
            "Regex email and North-American-style phone patterns over descriptor + resolution_description",
            ["descriptor", "resolution_description"],
            _example_rows(con, f"({email_where}) OR ({phone_where})", ["unique_key", "agency", "descriptor", "resolution_description"]),
            extra={"email_rows": email_count, "phone_rows": phone_count},
        )
    )

    # --- Null rates by agency (spike detection evidence) ---------------------
    spike_cols = [c for c in ["closed_date", "incident_zip", "descriptor", "resolution_description", "latitude", "longitude"] if c in columns]
    global_nulls = {c: missingness[c]["null_rate"] for c in spike_cols}
    agency_rows = _rows(
        con,
        f"""
        SELECT COALESCE(NULLIF(TRIM(agency), ''), '(missing)') AS agency, count(*) AS n,
               {", ".join(f"AVG(CASE WHEN NULLIF(TRIM({_quote(c)}), '') IS NULL THEN 1.0 ELSE 0.0 END) AS {_quote(c)}" for c in spike_cols)}
        FROM {src}
        GROUP BY 1
        HAVING count(*) >= 1000
        ORDER BY n DESC
        LIMIT 100
        """,
    )
    spikes = []
    for r in agency_rows:
        for c in spike_cols:
            rate = float(r[c] or 0.0)
            g = global_nulls[c]
            if rate >= g + 0.15 and rate >= 0.15:
                spikes.append({"agency": r["agency"], "rows": int(r["n"]), "column": c, "agency_null_rate": rate, "global_null_rate": g, "delta": rate - g})
    spikes.sort(key=lambda x: -x["delta"])
    issues.append(
        {
            "id": "null_spike_by_agency",
            "title": "Agency-level null-rate anomalies (candidate null spikes)",
            "count": len(spikes),
            "rate": None,
            "method": "Agency null rate vs global rate (agencies >= 1,000 rows; delta >= 0.15 and rate >= 0.15)",
            "columns": spike_cols,
            "examples": spikes[:8],
            "note": "Count is agency-column pairs flagged, not rows. Raw-year baselines can include real operational differences; used to calibrate the injector/detectors.",
        }
    )

    profile = {
        "dataset": "NYC 311 Service Requests (erm2-nwe9), calendar year 2023",
        "row_count": total,
        "source": table_source(),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "schema": {"columns": columns, "column_count": len(columns)},
        "missingness": missingness,
        "cardinality": cardinality,
        "issues": issues,
    }
    return profile


def render_markdown(profile: dict[str, Any]) -> str:
    lines = [
        "# Raw 2023 NYC 311 data profile",
        "",
        f"- Rows profiled: **{profile['row_count']:,}**",
        f"- Columns: **{profile['schema']['column_count']}**",
        f"- Generated: {profile['generated_at_utc']}",
        f"- Source table: `{profile['source']}`",
        "",
        "## Real quality issues found",
        "",
        "| Issue | Count | Rate | Method |",
        "|---|---:|---:|---|",
    ]
    for it in profile["issues"]:
        count = f"{it['count']:,}" if isinstance(it.get("count"), int) else str(it.get("count"))
        rate = f"{it['rate']*100:.3f}%" if isinstance(it.get("rate"), (int, float)) else "n/a"
        lines.append(f"| {it['title']} | {count} | {rate} | {it['method']} |")
    lines += ["", "## Examples", ""]
    for it in profile["issues"]:
        lines.append(f"### {it['title']}")
        lines.append("")
        ex = it.get("examples") or []
        if not ex:
            lines.append("_No examples available._")
        else:
            for e in ex[:5]:
                lines.append("- " + "; ".join(f"{k}={v}" for k, v in e.items()))
        lines.append("")
    # highlight top missingness columns
    miss = sorted(profile["missingness"].items(), key=lambda kv: -kv[1]["null_rate"])[:15]
    lines += ["## Highest missingness columns", "", "| Column | Null count | Null rate |", "|---|---:|---:|"]
    for c, v in miss:
        lines.append(f"| `{c}` | {v['null_count']:,} | {v['null_rate']*100:.2f}% |")
    lines += ["", "## Cardinalities", "", "| Column | Distinct |", "|---|---:|"]
    for c, n in profile["cardinality"].items():
        lines.append(f"| `{c}` | {n:,} |")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    profile = run_profile()
    OUT_JSON.write_text(json.dumps(profile, indent=2, ensure_ascii=False), encoding="utf-8")
    OUT_MD.write_text(render_markdown(profile), encoding="utf-8")
    print(f"wrote {OUT_JSON} and {OUT_MD}")
    for it in profile["issues"]:
        print(f"{it['id']}: count={it.get('count')} rate={it.get('rate')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
