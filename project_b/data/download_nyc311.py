"""Download NYC 311 Service Requests (erm2-nwe9) for calendar year 2023.

Deterministic paged download from the NYC Open Data Socrata API.

- Raw CSV stays under project_b/data/raw/ (untracked).
- A Parquet cache is written under project_b/data/cache/ (untracked).
- A small manifest with the exact query, row count, SHA-256 and timestamp is
  saved under project_b/results/raw_dataset_manifest.json.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = ROOT / "project_b/data/raw"
PARTS_DIR = RAW_DIR / "parts"
CACHE_DIR = ROOT / "project_b/data/cache"
CACHE_PATH = CACHE_DIR / "nyc311_2023.parquet"
RAW_CSV = RAW_DIR / "nyc311_2023.csv"
MANIFEST_PATH = ROOT / "project_b/results/raw_dataset_manifest.json"

DATASET_ID = "erm2-nwe9"
SOURCE_URL = f"https://data.cityofnewyork.us/resource/{DATASET_ID}.csv"
JSON_URL = f"https://data.cityofnewyork.us/resource/{DATASET_ID}.json"
WHERE = "created_date >= '2023-01-01T00:00:00' AND created_date < '2024-01-01T00:00:00'"
DEFAULT_PAGE_SIZE = 50_000
DEFAULT_WORKERS = 4
MAX_RETRIES = 6

_tls = threading.local()


def _session() -> requests.Session:
    s = getattr(_tls, "session", None)
    if s is None:
        s = requests.Session()
        _tls.session = s
    return s


def _get(params: dict[str, str], timeout: int = 240, url: str = SOURCE_URL) -> requests.Response:
    last: Exception | None = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            r = _session().get(url, params=params, timeout=timeout)
            if r.status_code == 200:
                return r
            last = RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")
        except Exception as exc:  # noqa: BLE001
            last = exc
        time.sleep(min(30.0, 2.0 * attempt))
    raise RuntimeError(f"download failed after {MAX_RETRIES} attempts: {last}")


def get_row_count() -> int:
    r = _get({"$select": "count(*)", "$where": WHERE}, url=JSON_URL)
    payload = r.json()
    return int(payload[0]["count"])


def _page_path(page: int) -> Path:
    return PARTS_DIR / f"part_{page:04d}.csv"


def _expected_data_rows(page: int, offset: int, count: int, page_size: int) -> int:
    return max(0, min(page_size, count - offset))


def _existing_page_ok(path: Path, expected_rows: int) -> bool:
    if not path.exists() or path.stat().st_size < 200:
        return False
    # Count newlines cheaply; an exact match avoids redownloading a complete part.
    with path.open("rb") as fh:
        lines = sum(chunk.count(b"\n") for chunk in iter(lambda: fh.read(1 << 20), b""))
    return lines == expected_rows + 1  # header + rows


def fetch_page(page: int, offset: int, expected_rows: int, page_size: int, fresh: bool = False) -> tuple[int, str]:
    path = _page_path(page)
    if not fresh and _existing_page_ok(path, expected_rows):
        return page, "cached"
    params = {
        "$where": WHERE,
        "$order": "unique_key",
        "$limit": str(page_size),
        "$offset": str(offset),
    }
    r = _get(params)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(r.content)
    os.replace(tmp, path)
    return page, f"{len(r.content)} bytes"


def combine_parts(parts: int, expected_rows: int, expected_count: int) -> tuple[int, str, int]:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    tmp_out = RAW_CSV.with_suffix(".csv.tmp")
    sha = hashlib.sha256()
    total_rows = 0
    with tmp_out.open("wb") as out:
        for page in range(parts):
            part = _page_path(page)
            with part.open("rb") as fh:
                header = fh.readline()
                if page == 0:
                    out.write(header)
                    sha.update(header)
                for line in fh:
                    if not line.strip():
                        continue
                    out.write(line)
                    sha.update(line)
                    total_rows += 1
    os.replace(tmp_out, RAW_CSV)
    if total_rows != expected_rows:
        raise RuntimeError(f"combined row count {total_rows} != expected {expected_rows} (API count {expected_count})")
    return total_rows, sha.hexdigest(), RAW_CSV.stat().st_size


def build_parquet_cache() -> None:
    import duckdb

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = CACHE_PATH.with_suffix(".parquet.tmp")
    con = duckdb.connect()
    con.execute(
        "COPY (SELECT * FROM read_csv_auto(?, header=true, all_varchar=true, sample_size=-1)) "
        "TO ? (FORMAT PARQUET, COMPRESSION ZSTD)",
        [str(RAW_CSV), str(tmp)],
    )
    con.close()
    os.replace(tmp, CACHE_PATH)


def read_columns() -> list[str]:
    import csv

    with RAW_CSV.open(encoding="utf-8", newline="") as fh:
        return next(csv.reader(fh))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=DEFAULT_WORKERS)
    parser.add_argument("--page-size", type=int, default=DEFAULT_PAGE_SIZE)
    parser.add_argument("--fresh", action="store_true", help="ignore cached page parts")
    parser.add_argument("--skip-parquet", action="store_true")
    args = parser.parse_args(argv)

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    PARTS_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    count = get_row_count()
    page_size = min(args.page_size, 50_000)
    pages = (count + page_size - 1) // page_size
    print(f"NYC 311 2023 rows={count:,} pages={pages} page_size={page_size:,} workers={args.workers}", flush=True)

    todo = []
    for page in range(pages):
        offset = page * page_size
        expected = _expected_data_rows(page, offset, count, page_size)
        path = _page_path(page)
        if not args.fresh and _existing_page_ok(path, expected):
            continue
        todo.append((page, offset, expected))
    print(f"pages to download: {len(todo)} (cached: {pages - len(todo)})", flush=True)

    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(fetch_page, p, off, exp, page_size, args.fresh): p for p, off, exp in todo}
        done = 0
        for fut in as_completed(futs):
            page, msg = fut.result()
            done += 1
            if done % 5 == 0 or done == len(todo):
                print(f"[download] {done}/{len(todo)} page={page} {msg} elapsed={time.time()-t0:.0f}s", flush=True)

    print("combining parts ...", flush=True)
    rows, sha256, size_bytes = combine_parts(pages, count, count)
    print(f"combined rows={rows:,} bytes={size_bytes:,} sha256={sha256}", flush=True)

    if not args.skip_parquet:
        print("building parquet cache ...", flush=True)
        build_parquet_cache()
        print(f"parquet cache: {CACHE_PATH} ({CACHE_PATH.stat().st_size:,} bytes)", flush=True)

    manifest: dict[str, Any] = {
        "dataset": "NYC 311 Service Requests from 2020 to Present",
        "dataset_id": DATASET_ID,
        "source_url": "https://data.cityofnewyork.us/resource/erm2-nwe9.json",
        "query": {"$where": WHERE, "$order": "unique_key"},
        "row_count": rows,
        "columns": read_columns(),
        "sha256": sha256,
        "csv_bytes": size_bytes,
        "csv_path": "project_b/data/raw/nyc311_2023.csv",
        "parquet_path": "project_b/data/cache/nyc311_2023.parquet",
        "downloaded_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"manifest: {MANIFEST_PATH}", flush=True)

    # Keep page parts only if the user wants resume; remove them after a clean combine.
    for page in range(pages):
        p = _page_path(page)
        if p.exists():
            p.unlink()
    try:
        PARTS_DIR.rmdir()
    except OSError:
        pass
    print(f"done in {time.time()-t0:.0f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
