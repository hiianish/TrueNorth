"""Tiny synthetic NYC 311-like fixtures for fast Project B unit tests (no network/data needed)."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from project_b.common import CORE_COLUMNS


def make_synthetic(n: int = 480) -> tuple[pd.DataFrame, dict[str, Any]]:
    rng = np.random.default_rng(7)
    zip_borough = {"10001": "MANHATTAN", "11201": "BROOKLYN", "11375": "QUEENS", "10451": "BRONX"}
    zips = list(zip_borough)
    complaints = {
        "Noise": "Loud Music/Party",
        "Water System": "Hydrant Running Full",
        "Street Condition": "Pothole",
        "Rodent": "Rat Sighting",
    }
    comps = list(complaints)
    rows = []
    base = pd.Timestamp("2023-06-01 08:00:00")
    for i in range(n):
        z = zips[i % len(zips)]
        c = comps[i % len(comps)]
        d = complaints[c]
        created = base + pd.Timedelta(minutes=7 * i)
        closed = created + pd.Timedelta(days=1, hours=(i % 5))
        status = "Closed" if i % 3 else "Open"
        resolution = (
            f"Case {100000 + i}: the issue was inspected and resolved by the agency on day {i % 17}."
            if status == "Closed"
            else f"Case {100000 + i}: the request is open and assigned to inspector {i % 23}."
        )
        rows.append(
            {
                "unique_key": str(100000 + i),
                "created_date": created.strftime("%Y-%m-%dT%H:%M:%S.000"),
                "closed_date": closed.strftime("%Y-%m-%dT%H:%M:%S.000"),
                "agency": ["HPD", "NYPD", "DSNY", "DOT"][i % 4],
                "agency_name": ["Housing", "Police", "Sanitation", "Transport"][i % 4],
                "complaint_type": c,
                "descriptor": d,
                "descriptor_2": "D1",
                "incident_zip": z,
                "city": "NEW YORK",
                "status": status,
                "resolution_description": resolution,
                "borough": zip_borough[z],
                "latitude": 40.70 + 0.002 * (i % 40),
                "longitude": -73.95 + 0.002 * (i % 40),
                "open_data_channel_type": "PHONE",
            }
        )
    df = pd.DataFrame(rows, columns=CORE_COLUMNS)
    ref: dict[str, Any] = {
        "columns": list(CORE_COLUMNS),
        "zip_to_borough": zip_borough,
        "zip_borough_counts": {z: {b: 100 if zip_borough[z] == b else 2 for b in set(zip_borough.values())} for z in zips},
        "zip_min_support": 5,
        "pair_counts": {c: {d: 100} for c, d in complaints.items()},
        "descriptor_to_complaints": {d: {c: 100} for c, d in complaints.items()},
        "complaint_to_descriptors": {c: {d: 100} for c, d in complaints.items()},
        "pair_min_support": 3,
        "agency_null_rates": {a: {k: 0.0 for k in ["closed_date", "incident_zip", "descriptor", "resolution_description", "latitude", "longitude", "complaint_type"]} for a in ["HPD", "NYPD", "DSNY", "DOT"]},
        "global_null_rates": {k: 0.0 for k in ["closed_date", "incident_zip", "descriptor", "resolution_description", "latitude", "longitude", "complaint_type"]},
        "agency_counts": {a: n // 4 for a in ["HPD", "NYPD", "DSNY", "DOT"]},
        "schema_profile": {
            **{c: {"logical_type": "string", "null_rate": 0.0, "top_values": {}, "mean_length": 10.0} for c in CORE_COLUMNS},
            "latitude": {"logical_type": "numeric", "null_rate": 0.0, "mean": 40.7, "std": 0.02, "top_values": {}},
            "longitude": {"logical_type": "numeric", "null_rate": 0.0, "mean": -73.95, "std": 0.02, "top_values": {}},
            "created_date": {"logical_type": "datetime", "null_rate": 0.0, "top_values": {}},
            "closed_date": {"logical_type": "datetime", "null_rate": 0.0, "top_values": {}},
        },
    }
    return df, ref
