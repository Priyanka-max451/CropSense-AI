"""
npk_lookup.py — nearest reference profile for soil N, P, K (kg/ha).

Data: data/karnataka_main_places_npk_project_ready_v1.csv (Karnataka only).
  source_type = published_measured  → values measured at/near that place (published study)
  source_type = regional_proxy      → values COPIED from another place's published profile
  source_type = fallback            → a statewide placeholder row; never matched here

Rules (no silent defaults):
  • Only rows with source_type in MATCHABLE_SOURCE_TYPES are matched.
  • If the nearest reference point is farther than NPK_MAX_DISTANCE_KM (env, default 75 km),
    no values are returned (NPKNotAvailable). The caller must then ask the user for
    soil-test values instead of borrowing Karnataka numbers for a distant location.
  • Every result states whether it is measured or a proxy, and the distance.
"""
import math
import os
from functools import lru_cache
from pathlib import Path

import pandas as pd

MATCHABLE_SOURCE_TYPES = ("published_measured", "regional_proxy")
MAX_DISTANCE_KM = float(os.getenv("NPK_MAX_DISTANCE_KM", "75"))
NPK_UNIT = "kg/ha (available nutrient)"


class NPKNotAvailable(Exception):
    """No reference NPK profile close enough to the requested location."""


def _find_data_path() -> Path:
    name = "karnataka_main_places_npk_project_ready_v1.csv"
    candidates = [
        Path(__file__).resolve().parent.parent / "data" / name,
        Path(__file__).resolve().parent / "data" / name,
    ]
    for p in candidates:
        if p.is_file():
            return p
    return candidates[0]


DATA_PATH = _find_data_path()


def _haversine_km(lat1, lon1, lat2, lon2):
    """Great-circle distance in km (mean Earth radius 6371 km)."""
    R = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dlat = p2 - p1
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlon / 2) ** 2
    return 2 * R * math.asin(math.sqrt(min(1.0, a)))


@lru_cache(maxsize=1)
def _reference_table() -> pd.DataFrame:
    df = pd.read_csv(DATA_PATH)
    df = df.dropna(subset=["latitude", "longitude", "N_model_input", "P_model_input", "K_model_input"])
    return df[df["source_type"].isin(MATCHABLE_SOURCE_TYPES)].reset_index(drop=True)


def get_nearest_npk(latitude: float, longitude: float, max_distance_km: float = None) -> dict:
    """Nearest matchable reference profile. Raises NPKNotAvailable when none is within range."""
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise ValueError(f"Invalid coordinates: {latitude}, {longitude}")
    limit = MAX_DISTANCE_KM if max_distance_km is None else max_distance_km
    df = _reference_table()
    if df.empty:
        raise NPKNotAvailable("NPK reference table is empty or missing.")

    dists = [_haversine_km(latitude, longitude, float(r.latitude), float(r.longitude)) for r in df.itertuples()]
    i = min(range(len(dists)), key=dists.__getitem__)
    best, best_d = df.iloc[i], dists[i]
    if best_d > limit:
        raise NPKNotAvailable(
            f"No soil nutrient reference within {limit:.0f} km (nearest: {best['reference_place']}, "
            f"{best['district']}, {best_d:.0f} km away). Reference data covers Karnataka only. "
            "Enter N, P, K from a soil test report to continue."
        )
    measured = best["source_type"] == "published_measured"
    return {
        "N": float(best["N_model_input"]),
        "P": float(best["P_model_input"]),
        "K": float(best["K_model_input"]),
        "unit": NPK_UNIT,
        "district": str(best["district"]),
        "reference_place": str(best["reference_place"]),
        "distance_km": round(best_d, 2),
        "source_type": str(best["source_type"]),
        "is_measured": bool(measured),
        "source_note": str(best["source_note"]),
        "label": ("Published measurement for this reference place" if measured else
                  "Regional proxy: values copied from another place's published profile"),
    }
