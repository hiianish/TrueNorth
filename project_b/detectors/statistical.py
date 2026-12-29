"""Statistical / ML detectors for all 12 NYC 311 data-quality problems.

Models use only the train split/reference maps; evaluation batches come from the held-out split.
"""

from __future__ import annotations

import math
import re
from typing import Any

import numpy as np
import pandas as pd
from rapidfuzz import fuzz
from scipy.stats import norm
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

from project_b.common import (
    CLOSED_CONTRADICTION_PHRASES,
    CORE_COLUMNS,
    NYC_LAT_MAX,
    NYC_LAT_MIN,
    NYC_LON_MAX,
    NYC_LON_MIN,
    OPEN_CONTRADICTION_PHRASES,
    PROBLEM_TYPES,
    parse_date_series,
    status_bucket,
)
from project_b.detectors.base import Alert


def _norm_text(s: Any) -> str:
    return re.sub(r"\s+", " ", str(s or "").strip().lower())


def _quick_profile(s: pd.Series) -> dict[str, Any]:
    s = s.astype("string")
    non_null = s.dropna()
    n = len(s)
    null_rate = float(s.isna().mean()) if n else 0.0
    sample = non_null.head(1000)
    numeric = pd.to_numeric(sample, errors="coerce")
    dt = pd.to_datetime(sample, errors="coerce", format="mixed")
    if len(sample) and numeric.notna().mean() >= 0.95:
        ltype = "numeric"
    elif len(sample) and dt.notna().mean() >= 0.95:
        ltype = "datetime"
    else:
        ltype = "string"
    out: dict[str, Any] = {"logical_type": ltype, "null_rate": null_rate, "dtype": str(s.dtype)}
    if ltype == "datetime" and len(sample):
        vals = pd.to_datetime(non_null, errors="coerce", format="mixed").dropna()
        if len(vals):
            out["min"] = str(vals.min())
            out["max"] = str(vals.max())
    if len(non_null):
        out["top_values"] = {str(k): int(v) for k, v in non_null.value_counts().head(5).items()}
        out["mean_length"] = float(non_null.str.len().mean())
    return out


class StatisticalDetectorSuite:
    detector = "statistical"

    def __init__(self, reference: dict[str, Any], train_df: pd.DataFrame):
        self.ref = reference
        self.train_df = train_df
        self.expected_columns = list(reference.get("columns") or CORE_COLUMNS)
        self._models: dict[str, Any] = {}
        self._fit_geo()
        self._fit_duration()

    # ------------------------------------------------------------------ training stats
    def _fit_geo(self) -> None:
        lat = pd.to_numeric(self.train_df.get("latitude"), errors="coerce")
        lon = pd.to_numeric(self.train_df.get("longitude"), errors="coerce")
        ok = lat.notna() & lon.notna()
        lat = lat[ok]
        lon = lon[ok]
        if len(lat) == 0:
            self.geo = {"med_lat": 40.7, "med_lon": -73.95, "s_lat": 0.1, "s_lon": 0.1, "threshold": 10.0}
            return
        s_lat = 1.4826 * float(np.median(np.abs(lat - float(np.median(lat)))))
        s_lon = 1.4826 * float(np.median(np.abs(lon - float(np.median(lon)))))
        s_lat = max(s_lat, 0.01)
        s_lon = max(s_lon, 0.01)
        self.geo = {
            "med_lat": float(np.median(lat)),
            "med_lon": float(np.median(lon)),
            "s_lat": s_lat,
            "s_lon": s_lon,
            "threshold": 10.0,
        }

    def _fit_duration(self) -> None:
        created = parse_date_series(self.train_df.get("created_date"))
        closed = parse_date_series(self.train_df.get("closed_date"))
        hours = ((closed - created).dt.total_seconds() / 3600.0).dropna()
        hours = hours[hours >= 0]
        if len(hours) == 0:
            self.duration = {"med": 24.0, "mad": 24.0, "threshold": -4.0}
            return
        med = float(np.median(hours))
        mad = 1.4826 * float(np.median(np.abs(hours - med)))
        mad = max(mad, 0.25)
        self.duration = {"med": med, "mad": mad, "threshold": -3.0}

    def _sample_train(self, n: int, seed: str) -> pd.DataFrame:
        if len(self.train_df) <= n:
            return self.train_df.copy()
        import hashlib

        h = hashlib.blake2b(seed.encode("utf-8"), digest_size=8).digest()
        rng = np.random.default_rng(int.from_bytes(h, "big"))
        idx = rng.permutation(len(self.train_df))[:n]
        return self.train_df.iloc[np.sort(idx)].reset_index(drop=True)

    def _ensure_pii_model(self) -> None:
        if "pii" in self._models:
            return
        from project_b.injector.injector import inject_batch

        base = self._sample_train(3000, "pii_train")
        neg_texts = (base["descriptor"].fillna("") + " " + base["resolution_description"].fillna("")).astype(str).tolist()
        pos_df, _ = inject_batch(base, "pii_in_free_text", self.ref, seed="pii_train_v1", rate=1.0)
        pos_texts = (pos_df["descriptor"].fillna("") + " " + pos_df["resolution_description"].fillna("")).astype(str).tolist()
        texts = neg_texts + pos_texts
        labels = [0] * len(neg_texts) + [1] * len(pos_texts)
        vec = TfidfVectorizer(ngram_range=(1, 2), min_df=2, max_features=20000, sublinear_tf=True)
        X = vec.fit_transform(texts)
        clf = LogisticRegression(max_iter=1000, class_weight="balanced", solver="liblinear")
        clf.fit(X, labels)
        self._models["pii"] = (vec, clf)

    def _ensure_contradiction_model(self) -> None:
        if "contradiction" in self._models:
            return
        base = self._sample_train(3000, "contradiction_train")
        neg = base["resolution_description"].fillna("").astype(str).tolist()
        rng = np.random.default_rng(20240101)
        pos = []
        for _ in range(len(neg)):
            phrases = CLOSED_CONTRADICTION_PHRASES if rng.random() < 0.5 else OPEN_CONTRADICTION_PHRASES
            phrase = str(rng.choice(phrases))
            if rng.random() < 0.5:
                pos.append(f"The request is not completed: {phrase}. An inspector still needs to review this case.")
            else:
                pos.append(f"Update: {phrase}. No further action will be taken.")
        texts = neg + pos
        labels = [0] * len(neg) + [1] * len(pos)
        vec = TfidfVectorizer(ngram_range=(1, 2), min_df=2, max_features=15000, sublinear_tf=True)
        X = vec.fit_transform(texts)
        clf = LogisticRegression(max_iter=1000, class_weight="balanced", solver="liblinear")
        clf.fit(X, labels)
        self._models["contradiction"] = (vec, clf)

    def _ensure_near_model(self) -> None:
        if "near_vec" in self._models:
            return
        base = self._sample_train(4000, "near_train")
        texts = base["resolution_description"].fillna("").astype(str).tolist()
        vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=2, max_features=20000, sublinear_tf=True)
        vec.fit(texts)
        self._models["near_vec"] = vec
        self._models["near_threshold"] = 0.92

    # ------------------------------------------------------------------ helpers
    def _batch_alert(self, problem: str, columns: list[str], confidence: float, reason: str, evidence: dict[str, Any]) -> Alert:
        return Alert(problem_type=problem, detector=self.detector, level="batch", row_ids=[], columns=columns, confidence=float(confidence), reason=reason, evidence=evidence)

    def _row_alert(self, problem: str, row_ids: list[int], columns: list[str], confidence: float, reason: str, evidence: dict[str, Any]) -> Alert:
        return Alert(problem_type=problem, detector=self.detector, level="row", row_ids=sorted({int(i) for i in row_ids}), columns=columns, confidence=float(confidence), reason=reason, evidence=evidence)

    # ------------------------------------------------------------------ 1 schema/header drift
    def renamed_or_dropped_column(self, df: pd.DataFrame) -> list[Alert]:
        actual = list(df.columns)
        missing = [c for c in self.expected_columns if c not in actual]
        extra = [c for c in actual if c not in self.expected_columns]
        if not missing and not extra:
            return []
        base_schema = self.ref.get("schema_profile", {})
        # profile-based similarity between each missing expected column and each extra actual column
        scored = []
        for m in missing:
            bprof = base_schema.get(m, {})
            for e in extra:
                aprof = _quick_profile(df[e])
                name_sim = fuzz.ratio(m.lower(), e.lower()) / 100.0
                type_score = 1.0 if (not bprof or bprof.get("logical_type") == aprof.get("logical_type")) else 0.0
                null_score = 1.0 - min(1.0, abs(float(bprof.get("null_rate", 0.0)) - float(aprof.get("null_rate", 0.0))))
                btop = set((bprof.get("top_values") or {}).keys())
                atop = set(aprof.get("top_values") or [])
                val_score = (len(btop & atop) / max(1, len(btop | atop))) if (btop or atop) else 0.0
                profile_sim = 0.4 * type_score + 0.25 * null_score + 0.35 * val_score
                score = 0.45 * name_sim + 0.55 * profile_sim
                scored.append({"missing": m, "extra": e, "name_similarity": round(name_sim, 3), "profile_similarity": round(profile_sim, 3), "score": round(score, 3)})
        scored.sort(key=lambda x: -x["score"])
        assigned = set()
        matched = []
        for item in scored:
            if item["missing"] in assigned or item["extra"] in assigned:
                continue
            assigned.add(item["missing"])
            assigned.add(item["extra"])
            matched.append(item)
        unresolved_missing = [m for m in missing if m not in assigned]
        unresolved_extra = [e for e in extra if e not in assigned]
        if matched:
            best = matched[0]
            reason = f"Header/profile drift: expected {best['missing']} is missing and extra {best['extra']} matches it (name sim {best['name_similarity']:.2f}, profile sim {best['profile_similarity']:.2f})."
            if unresolved_missing:
                reason += f" Also unmatched missing: {unresolved_missing}."
            conf = min(1.0, max(0.55, best["score"]))
        else:
            reason = f"Schema drift: expected columns {missing} missing with no matching extra column; unexpected {extra}."
            conf = 1.0
        return [
            self._batch_alert(
                "renamed_or_dropped_column",
                columns=missing + extra,
                confidence=conf,
                reason=reason,
                evidence={"allowed_columns": self.expected_columns, "actual_columns": actual, "missing": missing, "extra": extra, "matched_renames": matched, "unmatched_missing": unresolved_missing, "unmatched_extra": unresolved_extra},
            )
        ]

    # ------------------------------------------------------------------ 2 type drift
    def column_type_change(self, df: pd.DataFrame) -> list[Alert]:
        base_schema = self.ref.get("schema_profile", {})
        alerts = []
        # The clean contract types numeric columns (latitude/longitude) as float; count-like
        # string columns such as unique_key/incident_zip are intentionally strings.
        for col in ("latitude", "longitude"):
            if col not in df.columns:
                continue
            bprof = base_schema.get(col, {})
            btype = bprof.get("logical_type", "numeric")
            s = df[col]
            non_null = s.dropna()
            sample = non_null.head(1000)
            if len(sample) == 0:
                continue
            parse_rate = float(pd.to_numeric(sample, errors="coerce").notna().mean())
            native_numeric = bool(pd.api.types.is_numeric_dtype(s))
            if (btype == "numeric" and not native_numeric) or parse_rate < 0.95:
                alerts.append(
                    self._batch_alert(
                        "column_type_change",
                        columns=[col],
                        confidence=0.9,
                        reason=f"Inferred-type drift on {col}: native dtype is {s.dtype} (sample {sample.head(2).tolist()!r}); baseline expected {btype} with numeric parse rate ~1.0.",
                        evidence={"expected_type": btype, "actual_dtype": str(s.dtype), "numeric_parse_rate": parse_rate, "baseline_null_rate": bprof.get("null_rate"), "actual_null_rate": float(s.isna().mean())},
                    )
                )
        return alerts

    # ------------------------------------------------------------------ 3 date format change-point
    def date_format_switch(self, df: pd.DataFrame) -> list[Alert]:
        if "created_date" not in df.columns:
            return []
        s = df["created_date"].astype("string")
        non_null = s.dropna()
        if len(non_null) < 20:
            return []
        iso = non_null.str.match(r"^\d{4}-\d{2}-\d{2}").fillna(False).astype(int).to_numpy()
        ind = 1 - iso  # 1 = non-ISO/slash
        overall_rate = float(ind.mean())
        if overall_rate == 0.0 or overall_rate == 1.0:
            return []
        n = len(ind)
        best = {"z": 0.0, "idx": 0, "left": 0.0, "right": 0.0, "n1": 0, "n2": 0}
        lo = max(10, int(n * 0.1))
        hi = min(n - 10, int(n * 0.9))
        step = max(1, n // 200)
        for cut in range(lo, hi + 1, step):
            a = ind[:cut]
            b = ind[cut:]
            n1, n2 = len(a), len(b)
            if n1 < 10 or n2 < 10:
                continue
            p1, p2 = float(a.mean()), float(b.mean())
            p = float(np.clip((p1 * n1 + p2 * n2) / (n1 + n2), 1e-6, 1 - 1e-6))
            se = math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2))
            z = abs(p2 - p1) / max(se, 1e-9)
            if z > best["z"]:
                best = {"z": z, "idx": cut, "left": p1, "right": p2, "n1": n1, "n2": n2}
        if best["z"] >= 4.0 and abs(best["right"] - best["left"]) >= 0.25:
            p_value = float(2 * norm.sf(best["z"]))
            return [
                self._batch_alert(
                    "date_format_switch",
                    columns=["created_date"],
                    confidence=min(1.0, best["z"] / 10.0),
                    reason=f"Format change-point at row {best['idx']}: non-ISO date share jumps from {best['left']:.1%} to {best['right']:.1%} (two-proportion z={best['z']:.1f}, p={p_value:.2g}).",
                    evidence={"expected": "consistent ISO date format across batch", "change_point_index": best["idx"], "left_non_iso_rate": best["left"], "right_non_iso_rate": best["right"], "z": best["z"], "p_value": p_value, "threshold_z": 4.0},
                )
            ]
        return []

    # ------------------------------------------------------------------ 4 geo anomaly
    def lat_lon_swapped(self, df: pd.DataFrame) -> list[Alert]:
        lat = pd.to_numeric(df["latitude"], errors="coerce")
        lon = pd.to_numeric(df["longitude"], errors="coerce")
        present = lat.notna() & lon.notna()
        if not present.any():
            return []
        g = self.geo
        z_lat = (lat - g["med_lat"]).abs() / g["s_lat"]
        z_lon = (lon - g["med_lon"]).abs() / g["s_lon"]
        score = np.maximum(z_lat, z_lon)
        mask = present & (score > g["threshold"])
        idx = np.where(mask.to_numpy())[0].tolist()
        if not idx:
            return []
        ex = {int(i): {"latitude": float(lat.iloc[i]), "longitude": float(lon.iloc[i]), "robust_score": round(float(score.iloc[i]), 1)} for i in idx[:5]}
        return [
            self._row_alert(
                "lat_lon_swapped",
                idx,
                ["latitude", "longitude"],
                min(1.0, float(score[idx].min()) / (2 * g["threshold"])),
                f"{len(idx)} coordinates are extreme multivariate outliers vs the clean geographic baseline (robust score > {g['threshold']}; swapped lat/lon usually scores in the hundreds).",
                {"expected": f"robust coordinate score <= {g['threshold']} based on clean train median/MAD", "threshold": g["threshold"], "examples": ex},
            )
        ]

    # ------------------------------------------------------------------ 5 exact duplicate (blocking + distance 0)
    def exact_duplicates(self, df: pd.DataFrame) -> list[Alert]:
        if len(df) < 2:
            return []
        block_cols = ["complaint_type", "incident_zip", "created_date", "descriptor", "resolution_description"]
        missing_cols = [c for c in block_cols if c not in df.columns]
        if missing_cols:
            return []
        norm = df[block_cols].astype("string").fillna("").apply(lambda s: s.map(_norm_text))
        keys = norm.agg("§".join, axis=1)
        seen: dict[str, int] = {}
        idx = []
        pairs = {}
        for i, k in enumerate(keys):
            if k in seen:
                idx.append(i)
                if len(pairs) < 10:
                    pairs[str(i)] = seen[k]
            else:
                seen[k] = i
        if not idx:
            return []
        return [
            self._row_alert(
                "exact_duplicates",
                idx,
                block_cols,
                1.0,
                f"{len(idx)} rows have normalized blocking similarity 1.0 / distance 0 to an earlier row.",
                {"expected": "unique business rows; nearest-neighbor similarity < 1.0", "threshold": 1.0, "nearest_neighbors": pairs},
            )
        ]

    # ------------------------------------------------------------------ 6 near duplicates (TF-IDF + time proximity)
    def near_duplicates(self, df: pd.DataFrame) -> list[Alert]:
        needed = ["complaint_type", "incident_zip", "descriptor", "resolution_description", "created_date"]
        if any(c not in df.columns for c in needed):
            return []
        self._ensure_near_model()
        vec = self._models["near_vec"]
        ts = parse_date_series(df["created_date"])
        blocks: dict[tuple[str, str, str], list[int]] = {}
        for i in range(len(df)):
            if pd.isna(ts.iloc[i]):
                continue
            key = (str(df.at[i, "complaint_type"] or "").strip(), str(df.at[i, "incident_zip"] or "").strip(), str(df.at[i, "descriptor"] or "").strip())
            blocks.setdefault(key, []).append(i)
        candidate_rows: set[int] = set()
        for _, idxs in blocks.items():
            if len(idxs) < 2:
                continue
            idxs_sorted = sorted(idxs, key=lambda i: ts.iloc[i])
            for a_pos in range(len(idxs_sorted)):
                ia = idxs_sorted[a_pos]
                for b_pos in range(a_pos + 1, len(idxs_sorted)):
                    ib = idxs_sorted[b_pos]
                    delta_min = (ts.iloc[ib] - ts.iloc[ia]).total_seconds() / 60.0
                    if delta_min > 120:
                        break
                    if delta_min <= 30.0:
                        candidate_rows.add(ia)
                        candidate_rows.add(ib)
        if not candidate_rows:
            return []
        cand = sorted(candidate_rows)
        norm_texts = {i: _norm_text(df.at[i, "resolution_description"]) for i in cand}
        texts = df.loc[cand, "resolution_description"].fillna("").astype(str).tolist()
        X = vec.transform(texts)
        sims = (X @ X.T).toarray()
        flagged = set()
        pairs = []
        pos = {row: j for j, row in enumerate(cand)}

        def _near(ia: int, ib: int, cosine: float) -> tuple[bool, str]:
            a, b = norm_texts[ia], norm_texts[ib]
            if a and b and a != b:
                short, long_ = (a, b) if len(a) <= len(b) else (b, a)
                if short in long_ and (len(long_) - len(short)) <= 120:
                    return True, "containment"
            if cosine >= 0.92:
                return True, "cosine"
            return False, ""

        for _, idxs in blocks.items():
            if len(idxs) < 2:
                continue
            idxs_sorted = sorted(idxs, key=lambda i: ts.iloc[i])
            for a_pos in range(len(idxs_sorted)):
                ia = idxs_sorted[a_pos]
                for b_pos in range(a_pos + 1, len(idxs_sorted)):
                    ib = idxs_sorted[b_pos]
                    delta_min = (ts.iloc[ib] - ts.iloc[ia]).total_seconds() / 60.0
                    if delta_min > 30.0:
                        break
                    sim = float(sims[pos[ia], pos[ib]])
                    ok, why = _near(ia, ib, sim)
                    if ok:
                        flagged.add(ib)
                        if len(pairs) < 10:
                            pairs.append({"later": ib, "earlier": ia, "cosine": round(sim, 3), "minutes_apart": round(delta_min, 2), "signal": why})
        if not flagged:
            return []
        return [
            self._row_alert(
                "near_duplicates",
                sorted(flagged),
                ["created_date", "resolution_description", "complaint_type", "incident_zip", "descriptor"],
                0.85,
                f"{len(flagged)} rows match an earlier row in the same blocking key within 30 minutes: TF-IDF cosine >= 0.92 or one normalized resolution is contained in the other (<=120 extra chars).",
                {"expected": "cosine < 0.92 and no near-containment within 30 minutes", "threshold": 0.92, "time_window_minutes": 30.0, "candidate_pairs": pairs},
            )
        ]

    # ------------------------------------------------------------------ 7 null spike (binomial + multiple testing)
    def null_spike_agency(self, df: pd.DataFrame) -> list[Alert]:
        if "agency" not in df.columns:
            return []
        base_agency = self.ref.get("agency_null_rates", {})
        base_global = self.ref.get("global_null_rates", {})
        cols = ["closed_date", "incident_zip", "descriptor", "resolution_description", "latitude", "longitude"]
        cols = [c for c in cols if c in df.columns]
        agencies = df["agency"].astype("string").fillna("(missing)")
        counts = agencies.value_counts()
        eligible = [(str(a), int(n)) for a, n in counts.items() if int(n) >= 50]
        if not eligible:
            return []
        m_tests = max(1, len(eligible) * len(cols))
        alpha = 0.001
        z_crit = float(norm.isf(alpha / m_tests))
        flagged = []
        for agency, n_a in eligible:
            sub = df.loc[agencies == agency]
            for col in cols:
                non_null = sub[col].astype("string").fillna("").str.strip()
                nulls = int(non_null.eq("").sum())
                obs = nulls / n_a
                p0 = float((base_agency.get(agency) or {}).get(col, base_global.get(col, 0.0)))
                p0_adj = min(max(p0, 1e-4), 1 - 1e-4)
                se = math.sqrt(p0_adj * (1 - p0_adj) / n_a)
                z = (obs - p0_adj) / max(se, 1e-9)
                p_value = float(norm.sf(z))
                if nulls >= 20 and z >= z_crit and (obs - p0) >= 0.015 and obs >= 0.015:
                    flagged.append({"agency": agency, "column": col, "n": n_a, "nulls": nulls, "observed": obs, "baseline": p0, "z": z, "p": p_value})
        if not flagged:
            return []
        flagged.sort(key=lambda x: -x["z"])
        top = flagged[0]
        return [
            self._batch_alert(
                "null_spike_agency",
                columns=[top["column"]],
                confidence=min(1.0, top["z"] / max(z_crit, 1.0) / 2.0 + 0.5),
                reason=f"Agency {top['agency']} null rate on {top['column']} is {top['observed']:.1%} vs baseline {top['baseline']:.1%} (binomial z={top['z']:.1f}, p={top['p']:.1e}, Bonferroni z_crit={z_crit:.2f}).",
                evidence={"baseline": top["baseline"], "observed": top["observed"], "agency": top["agency"], "z": top["z"], "p_value": top["p"], "alpha": alpha, "tests": m_tests, "threshold": z_crit},
            )
        ]

    # ------------------------------------------------------------------ 8 closed < created (robust duration)
    def closed_before_created(self, df: pd.DataFrame) -> list[Alert]:
        created = parse_date_series(df["created_date"])
        closed = parse_date_series(df["closed_date"])
        hours = (closed - created).dt.total_seconds() / 3600.0
        valid = hours.notna()
        if not valid.any():
            return []
        d = self.duration
        z = (hours - d["med"]) / d["mad"]
        mask = valid & (z < d["threshold"]) & (hours < 0)
        idx = np.where(mask.to_numpy())[0].tolist()
        if not idx:
            return []
        ex = {int(i): {"duration_hours": round(float(hours.iloc[i]), 2), "robust_z": round(float(z.iloc[i]), 1)} for i in idx[:5]}
        return [
            self._row_alert(
                "closed_before_created",
                idx,
                ["created_date", "closed_date"],
                0.95,
                f"{len(idx)} rows have negative duration and robust z below {d['threshold']} vs clean train duration median {d['med']:.1f}h (MAD {d['mad']:.1f}h).",
                {"expected": f"duration >= 0 hours and robust z >= {d['threshold']}", "threshold": d["threshold"], "baseline_median_hours": d["med"], "examples": ex},
            )
        ]

    # ------------------------------------------------------------------ 9 zip/borough probability
    def zip_borough_mismatch(self, df: pd.DataFrame) -> list[Alert]:
        counts = self.ref.get("zip_borough_counts", {})
        min_support = int(self.ref.get("zip_min_support", 5))
        alpha = 0.5
        idx = []
        examples = {}
        for i in range(len(df)):
            z = str(df.at[i, "incident_zip"]).strip()
            b = str(df.at[i, "borough"]).strip().upper()
            cmap = counts.get(z)
            if not cmap:
                continue
            total = sum(cmap.values())
            if total < min_support:
                continue
            p = (int(cmap.get(b, 0)) + alpha) / (total + alpha * 5.0)
            if p < 0.12:
                idx.append(i)
                if len(examples) < 5:
                    expected_b = max(cmap.items(), key=lambda kv: (kv[1], kv[0]))[0]
                    examples[str(i)] = {"incident_zip": z, "borough": b, "p_borough_given_zip": round(p, 4), "expected_borough": expected_b}
        if not idx:
            return []
        return [
            self._row_alert(
                "zip_borough_mismatch",
                idx,
                ["incident_zip", "borough"],
                0.85,
                f"{len(idx)} rows have smoothed empirical P(borough|ZIP) < 0.12 in the train reference.",
                {"expected": "P(borough|ZIP) >= 0.12", "threshold": 0.12, "examples": examples},
            )
        ]

    # ------------------------------------------------------------------ 10 conditional probability complaint|descriptor
    def complaint_descriptor_mismatch(self, df: pd.DataFrame) -> list[Alert]:
        desc_to_comp = self.ref.get("descriptor_to_complaints", {})
        alpha = 0.5
        idx = []
        examples = {}
        for i in range(len(df)):
            c = str(df.at[i, "complaint_type"]).strip()
            d = str(df.at[i, "descriptor"]).strip()
            cmap = desc_to_comp.get(d)
            if not cmap:
                continue
            total = sum(cmap.values())
            if total < 20:
                continue
            p = (int(cmap.get(c, 0)) + alpha) / (total + alpha * max(1, len(cmap)))
            if p < 0.05:
                idx.append(i)
                if len(examples) < 5:
                    expected_c = max(cmap.items(), key=lambda kv: (kv[1], kv[0]))[0]
                    examples[str(i)] = {"complaint_type": c, "descriptor": d, "p_complaint_given_descriptor": round(p, 4), "dominant_complaint_type": expected_c}
        if not idx:
            return []
        return [
            self._row_alert(
                "complaint_descriptor_mismatch",
                idx,
                ["complaint_type", "descriptor"],
                0.8,
                f"{len(idx)} rows have smoothed empirical P(complaint_type|descriptor) < 0.05 in the train reference.",
                {"expected": "P(complaint_type|descriptor) >= 0.05", "threshold": 0.05, "examples": examples},
            )
        ]

    # ------------------------------------------------------------------ 11 resolution/status ML classifier
    def resolution_status_contradiction(self, df: pd.DataFrame) -> list[Alert]:
        self._ensure_contradiction_model()
        vec, clf = self._models["contradiction"]
        texts = df["resolution_description"].fillna("").astype(str).tolist()
        probs = clf.predict_proba(vec.transform(texts))[:, 1]
        mask = probs >= 0.55
        idx = np.where(mask)[0].tolist()
        if not idx:
            return []
        ex = {int(i): {"probability": round(float(probs[i]), 3), "status": str(df.at[i, "status"]), "text": str(df.at[i, "resolution_description"])[:120]} for i in idx[:5]}
        return [
            self._row_alert(
                "resolution_status_contradiction",
                idx,
                ["status", "resolution_description"],
                0.8,
                f"{len(idx)} rows have a contradiction-like Resolution Description by the TF-IDF + logistic classifier (probability >= 0.55).",
                {"expected": "resolution text consistent with status (classifier probability < 0.55)", "threshold": 0.55, "examples": ex},
            )
        ]

    # ------------------------------------------------------------------ 12 PII ML classifier
    def pii_in_free_text(self, df: pd.DataFrame) -> list[Alert]:
        self._ensure_pii_model()
        vec, clf = self._models["pii"]
        texts = (df["descriptor"].fillna("") + " " + df["resolution_description"].fillna("")).astype(str).tolist()
        probs = clf.predict_proba(vec.transform(texts))[:, 1]
        mask = probs >= 0.65
        idx = np.where(mask)[0].tolist()
        if not idx:
            return []
        ex = {int(i): {"probability": round(float(probs[i]), 3), "text": texts[i][:120]} for i in idx[:5]}
        return [
            self._row_alert(
                "pii_in_free_text",
                idx,
                ["descriptor", "resolution_description"],
                0.8,
                f"{len(idx)} rows have PII-like free text according to the TF-IDF + logistic classifier trained on synthetic PII training injections (probability >= 0.65).",
                {"expected": "no personal data patterns (classifier probability < 0.65)", "threshold": 0.65, "examples": ex},
            )
        ]

    # ------------------------------------------------------------------ dispatch
    def detect(self, problem_type: str, df: pd.DataFrame) -> list[Alert]:
        if problem_type not in PROBLEM_TYPES:
            raise ValueError(problem_type)
        fn = getattr(self, problem_type)
        return fn(df)
