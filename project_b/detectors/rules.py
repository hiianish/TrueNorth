"""Declarative rule / schema detectors for all 12 NYC 311 data-quality problems."""

from __future__ import annotations

import math
import re
from typing import Any

import numpy as np
import pandas as pd

from project_b.common import (
    BOROUGHS,
    CORE_COLUMNS,
    EMAIL_RE,
    ISO_DATE_RE,
    NYC_LAT_MAX,
    NYC_LAT_MIN,
    NYC_LON_MAX,
    NYC_LON_MIN,
    PHONE_RE,
    PROBLEM_TYPES,
    parse_date_series,
    resolution_status_contradiction,
)
from project_b.detectors.base import Alert

_BUSINESS_COLS = [c for c in CORE_COLUMNS if c != "unique_key"]


def _norm_text(s: Any) -> str:
    return re.sub(r"\s+", " ", str(s or "").strip().lower())


class RuleDetectorSuite:
    detector = "rule"

    def __init__(self, reference: dict[str, Any]):
        self.ref = reference
        self.expected_columns = list(reference.get("columns") or CORE_COLUMNS)

    # ------------------------------------------------------------------ helpers
    def _batch_alert(self, problem: str, columns: list[str], confidence: float, reason: str, evidence: dict[str, Any]) -> Alert:
        return Alert(problem_type=problem, detector=self.detector, level="batch", row_ids=[], columns=columns, confidence=float(confidence), reason=reason, evidence=evidence)

    def _row_alert(self, problem: str, row_ids: list[int], columns: list[str], confidence: float, reason: str, evidence: dict[str, Any]) -> Alert:
        return Alert(problem_type=problem, detector=self.detector, level="row", row_ids=sorted({int(i) for i in row_ids}), columns=columns, confidence=float(confidence), reason=reason, evidence=evidence)

    # ------------------------------------------------------------------ 1 schema
    def renamed_or_dropped_column(self, df: pd.DataFrame) -> list[Alert]:
        actual = list(df.columns)
        missing = [c for c in self.expected_columns if c not in actual]
        extra = [c for c in actual if c not in self.expected_columns]
        if not missing and not extra:
            return []
        return [
            self._batch_alert(
                "renamed_or_dropped_column",
                columns=missing + extra,
                confidence=1.0,
                reason=f"Schema contract violated: missing expected columns {missing}; unexpected columns {extra}.",
                evidence={"allowed_columns": self.expected_columns, "actual_columns": actual, "missing": missing, "extra": extra},
            )
        ]

    # ------------------------------------------------------------------ 2 type
    def column_type_change(self, df: pd.DataFrame) -> list[Alert]:
        expected_numeric = [c for c in ("latitude", "longitude") if c in self.expected_columns]
        alerts = []
        for col in expected_numeric:
            if col not in df.columns:
                continue
            s = df[col]
            if not pd.api.types.is_numeric_dtype(s):
                sample = s.dropna().head(3).tolist()
                alerts.append(
                    self._batch_alert(
                        "column_type_change",
                        columns=[col],
                        confidence=1.0,
                        reason=f"Column {col} has dtype {s.dtype} (values like {sample}); expected numeric float.",
                        evidence={"expected_type": "numeric float", "actual_dtype": str(s.dtype), "sample_values": [str(x) for x in sample]},
                    )
                )
        return alerts

    # ------------------------------------------------------------------ 3 date formats
    def date_format_switch(self, df: pd.DataFrame) -> list[Alert]:
        col = "created_date"
        if col not in df.columns:
            return []
        s = df[col].astype("string")
        non_null = s.dropna()
        if non_null.empty:
            return []
        is_iso = non_null.str.match(ISO_DATE_RE.pattern).fillna(False)
        n_non_iso = int((~is_iso).sum())
        if n_non_iso == 0:
            return []
        first_bad = int(non_null.index[~is_iso][0])
        examples = non_null[~is_iso].head(3).tolist()
        return [
            self._batch_alert(
                "date_format_switch",
                columns=[col],
                confidence=min(1.0, n_non_iso / max(1, len(non_null)) + 0.5),
                reason=f"{n_non_iso}/{len(non_null)} created_date values are not ISO format (first non-ISO at row {first_bad}; examples: {examples}).",
                evidence={"expected": "ISO YYYY-MM-DDTHH:MM:SS", "non_iso_count": n_non_iso, "non_null_count": len(non_null), "first_non_iso_index": first_bad, "examples": examples},
            )
        ]

    # ------------------------------------------------------------------ 4 lat/lon swapped
    def lat_lon_swapped(self, df: pd.DataFrame) -> list[Alert]:
        lat = pd.to_numeric(df["latitude"], errors="coerce")
        lon = pd.to_numeric(df["longitude"], errors="coerce")
        present = lat.notna() & lon.notna()
        bad = present & (~lat.between(NYC_LAT_MIN, NYC_LAT_MAX) | ~lon.between(NYC_LON_MIN, NYC_LON_MAX))
        idx = np.where(bad.to_numpy())[0].tolist()
        if not idx:
            return []
        ex = {int(i): {"latitude": float(lat.iloc[i]), "longitude": float(lon.iloc[i])} for i in idx[:5]}
        return [
            self._row_alert(
                "lat_lon_swapped",
                idx,
                ["latitude", "longitude"],
                1.0,
                f"{len(idx)} rows have coordinates outside the NYC bounding box; likely swapped or invalid latitude/longitude.",
                {"expected_bounds": {"latitude": [NYC_LAT_MIN, NYC_LAT_MAX], "longitude": [NYC_LON_MIN, NYC_LON_MAX]}, "examples": ex},
            )
        ]

    # ------------------------------------------------------------------ 5 exact duplicates
    def exact_duplicates(self, df: pd.DataFrame) -> list[Alert]:
        cols = [c for c in _BUSINESS_COLS if c in df.columns]
        if not cols or len(df) < 2:
            return []
        dup_mask = df.duplicated(subset=cols, keep="first")
        idx = np.where(dup_mask.to_numpy())[0].tolist()
        if not idx:
            return []
        # map each duplicated row to its first occurrence for evidence
        first_pos = {}
        pairs = {}
        for pos, key in enumerate(df[cols].astype("string").fillna("\\N").agg("§".join, axis=1)):
            if key in first_pos and pos in set(idx):
                pairs[int(pos)] = int(first_pos[key])
            elif key not in first_pos:
                first_pos[key] = pos
        return [
            self._row_alert(
                "exact_duplicates",
                idx,
                cols,
                1.0,
                f"{len(idx)} later rows are exact duplicates of an earlier row on all {len(cols)} business columns.",
                {"hash_method": "exact business-column hash", "duplicate_of": {str(k): v for k, v in list(pairs.items())[:10]}},
            )
        ]

    # ------------------------------------------------------------------ 6 near duplicates
    def near_duplicates(self, df: pd.DataFrame) -> list[Alert]:
        needed = ["complaint_type", "incident_zip", "descriptor", "resolution_description", "created_date"]
        if any(c not in df.columns for c in needed):
            return []
        ts = parse_date_series(df["created_date"])
        groups: dict[tuple[str, str, str, str], list[int]] = {}
        norm_cols = ["complaint_type", "incident_zip", "descriptor", "resolution_description"]
        norm = df[norm_cols].astype("string").fillna("").apply(lambda s: s.map(_norm_text))
        for i in range(len(df)):
            if pd.isna(ts.iloc[i]):
                continue
            key = tuple(norm.iloc[i].tolist())
            groups.setdefault(key, []).append(i)
        flagged: set[int] = set()
        pairs = []
        for key, idxs in groups.items():
            if len(idxs) < 2:
                continue
            idxs_sorted = sorted(idxs, key=lambda i: ts.iloc[i])
            for j in range(1, len(idxs_sorted)):
                later = idxs_sorted[j]
                earlier = idxs_sorted[j - 1]
                delta_min = abs((ts.iloc[later] - ts.iloc[earlier]).total_seconds()) / 60.0
                if delta_min <= 30.0:
                    flagged.add(later)
                    pairs.append({"later": later, "earlier": earlier, "minutes_apart": round(delta_min, 2)})
        if not flagged:
            return []
        return [
            self._row_alert(
                "near_duplicates",
                sorted(flagged),
                ["created_date", "complaint_type", "incident_zip", "descriptor", "resolution_description"],
                0.9,
                f"{len(flagged)} rows match an earlier row on normalized text/descriptor/zip and are within 30 minutes (timestamp-only near-duplicates).",
                {"threshold_minutes": 30.0, "candidate_pairs": pairs[:10]},
            )
        ]

    # ------------------------------------------------------------------ 7 null spike
    def null_spike_agency(self, df: pd.DataFrame) -> list[Alert]:
        if "agency" not in df.columns:
            return []
        baseline_cols = ["closed_date", "incident_zip", "descriptor", "resolution_description", "latitude", "longitude"]
        base_agency = self.ref.get("agency_null_rates", {})
        base_global = self.ref.get("global_null_rates", {})
        agencies = df["agency"].astype("string").fillna("(missing)")
        agency_counts = agencies.value_counts()
        flagged = []
        for agency, n_a in agency_counts.items():
            n_a = int(n_a)
            if n_a < 50:
                continue
            sub = df.loc[agencies == agency]
            for col in baseline_cols:
                if col not in df.columns:
                    continue
                nulls = int(sub[col].astype("string").fillna("").str.strip().eq("").sum())
                obs = float(nulls) / n_a
                p0 = float((base_agency.get(str(agency)) or {}).get(col, base_global.get(col, 0.0)))
                se = math.sqrt(max(p0 * (1 - p0), 1e-6) / n_a)
                # Rule: absolute threshold and a clear jump over baseline (also require statistical-ish margin).
                delta = obs - p0
                if nulls >= 20 and obs >= 0.015 and delta >= max(0.015, 6.0 * se):
                    flagged.append({"agency": str(agency), "column": col, "n": n_a, "nulls": nulls, "observed_null_rate": obs, "baseline_null_rate": p0, "delta": delta, "se": se})
        if not flagged:
            return []
        flagged.sort(key=lambda x: -x["delta"])
        top = flagged[0]
        return [
            self._batch_alert(
                "null_spike_agency",
                columns=[top["column"]],
                confidence=min(1.0, max(0.5, top["delta"] / 0.1)),
                reason=f"Agency {top['agency']} null rate on {top['column']} is {top['observed_null_rate']:.1%} vs baseline {top['baseline_null_rate']:.1%} (+{top['delta']:.1%}) over {top['n']} rows.",
                evidence={"agency": top["agency"], "baseline": top["baseline_null_rate"], "observed": top["observed_null_rate"], "threshold": "obs>=15% and delta>=max(2%,4*SE)", "flagged_agency_columns": flagged[:10]},
            )
        ]

    # ------------------------------------------------------------------ 8 closed < created
    def closed_before_created(self, df: pd.DataFrame) -> list[Alert]:
        created = parse_date_series(df["created_date"])
        closed = parse_date_series(df["closed_date"])
        bad = created.notna() & closed.notna() & (closed < created)
        idx = np.where(bad.to_numpy())[0].tolist()
        if not idx:
            return []
        ex = {int(i): {"created_date": str(df.at[i, "created_date"]), "closed_date": str(df.at[i, "closed_date"])} for i in idx[:5]}
        return [
            self._row_alert(
                "closed_before_created",
                idx,
                ["created_date", "closed_date"],
                1.0,
                f"{len(idx)} rows have closed_date earlier than created_date (negative duration).",
                {"expected": "closed_date >= created_date", "examples": ex},
            )
        ]

    # ------------------------------------------------------------------ 9 zip/borough
    def zip_borough_mismatch(self, df: pd.DataFrame) -> list[Alert]:
        zmap = self.ref.get("zip_to_borough", {})
        idx = []
        examples = {}
        for i in range(len(df)):
            z = str(df.at[i, "incident_zip"]).strip()
            b = str(df.at[i, "borough"]).strip().upper()
            expected = zmap.get(z)
            if expected is not None and b and expected != b:
                idx.append(i)
                if len(examples) < 5:
                    examples[str(i)] = {"incident_zip": z, "borough": b, "expected_borough": expected}
        if not idx:
            return []
        return [
            self._row_alert(
                "zip_borough_mismatch",
                idx,
                ["incident_zip", "borough"],
                0.99,
                f"{len(idx)} rows have a ZIP whose reference majority borough differs from the row's borough.",
                {"expected_borough": "lookup from train reference zip_to_borough", "examples": examples},
            )
        ]

    # ------------------------------------------------------------------ 10 complaint/descriptor
    def complaint_descriptor_mismatch(self, df: pd.DataFrame) -> list[Alert]:
        pairs = self.ref.get("pair_counts", {})
        min_support = int(self.ref.get("pair_min_support", 3))
        idx = []
        examples = {}
        for i in range(len(df)):
            c = str(df.at[i, "complaint_type"]).strip()
            d = str(df.at[i, "descriptor"]).strip()
            if not c or not d:
                continue
            n = int((pairs.get(c) or {}).get(d, 0))
            if n < min_support:
                idx.append(i)
                if len(examples) < 5:
                    examples[str(i)] = {"complaint_type": c, "descriptor": d, "train_pair_count": n}
        if not idx:
            return []
        return [
            self._row_alert(
                "complaint_descriptor_mismatch",
                idx,
                ["complaint_type", "descriptor"],
                0.85,
                f"{len(idx)} rows have a (Complaint Type, Descriptor) pair seen fewer than {min_support} times in the train reference (likely inconsistent pair).",
                {"expected": f"pair count >= {min_support} in train reference", "threshold": min_support, "examples": examples},
            )
        ]

    # ------------------------------------------------------------------ 11 status/resolution
    def resolution_status_contradiction(self, df: pd.DataFrame) -> list[Alert]:
        idx = []
        examples = {}
        for i in range(len(df)):
            phrase = resolution_status_contradiction(df.at[i, "status"], df.at[i, "resolution_description"])
            if phrase is not None:
                idx.append(i)
                if len(examples) < 5:
                    examples[str(i)] = {"status": str(df.at[i, "status"]), "matched_phrase": phrase}
        if not idx:
            return []
        return [
            self._row_alert(
                "resolution_status_contradiction",
                idx,
                ["status", "resolution_description"],
                0.8,
                f"{len(idx)} rows have a Resolution Description phrase that contradicts the Status (e.g., {list(examples.values())[0]['matched_phrase']!r}).",
                {"expected_status_phrases": "closed statuses must not say still open/pending/will inspect; open statuses must not say resolved/closed", "examples": examples},
            )
        ]

    # ------------------------------------------------------------------ 12 PII regex
    def pii_in_free_text(self, df: pd.DataFrame) -> list[Alert]:
        idx = []
        examples = {}
        for i in range(len(df)):
            for col in ("descriptor", "resolution_description"):
                if col not in df.columns:
                    continue
                s = str(df.at[i, col] or "")
                if EMAIL_RE.search(s) or PHONE_RE.search(s):
                    idx.append(i)
                    if len(examples) < 5:
                        examples[str(i)] = {"column": col, "email_match": bool(EMAIL_RE.search(s)), "phone_match": bool(PHONE_RE.search(s))}
                    break
        if not idx:
            return []
        return [
            self._row_alert(
                "pii_in_free_text",
                idx,
                ["descriptor", "resolution_description"],
                0.95,
                f"{len(idx)} rows contain an email or phone-number pattern in Descriptor/Resolution Description.",
                {"expected": "no email/phone patterns in free text", "pattern": "email + North-American phone regex", "examples": examples},
            )
        ]

    # ------------------------------------------------------------------ dispatch
    def detect(self, problem_type: str, df: pd.DataFrame) -> list[Alert]:
        if problem_type not in PROBLEM_TYPES:
            raise ValueError(problem_type)
        fn = getattr(self, problem_type)
        return fn(df)
