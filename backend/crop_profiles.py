"""
crop_profiles.py — data-derived explanations for crop recommendations.

For each crop, the typical range of every input is taken from the crop model's own
training data (datasets/Crop_recommendation_clean.csv): the 5th–95th percentile of the
rows labelled with that crop. A recommendation is then explained by stating which of
the user's inputs fall inside, below or above that crop's typical range.

Soil compatibility uses the soil–crop association table in
backend/create_clean_dataset.py (the same table used to assign the dataset's soil column).

These explanations describe the model's training data. They are NOT field trials and do
not prove that a crop will succeed at a location.
"""
import os
from functools import lru_cache

import pandas as pd

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_PATH = os.path.join(ROOT_DIR, "datasets", "Crop_recommendation_clean.csv")

FEATURES = {
    "N": ("Nitrogen", "kg/ha"),
    "P": ("Phosphorus", "kg/ha"),
    "K": ("Potassium", "kg/ha"),
    "temperature": ("Temperature", "°C"),
    "humidity": ("Humidity", "%"),
    "ph": ("Soil pH", ""),
    "rainfall": ("Rainfall", "mm"),
}
WEATHER_FEATURES = ("temperature", "humidity", "rainfall")


@lru_cache(maxsize=1)
def _profiles() -> dict:
    df = pd.read_csv(DATA_PATH)
    out = {}
    for crop, g in df.groupby("label"):
        out[crop] = {f: (float(g[f].quantile(0.05)), float(g[f].quantile(0.95))) for f in FEATURES}
    return out


def _soil_table() -> dict:
    from backend.create_clean_dataset import AGRONOMIC_SOIL_DISTRIBUTION
    return AGRONOMIC_SOIL_DISTRIBUTION


def explain(crop: str, inputs: dict, soil_type: str) -> dict:
    """inputs: {N, P, K, temperature, humidity, ph, rainfall}. Returns explanation dict."""
    key = crop.lower()
    prof = _profiles().get(key)
    if prof is None:
        return {"factors": [], "summary": "No training profile available for this crop.",
                "soil_compatibility": None, "weather_suitability": None}

    factors = []
    for f, (label, unit) in FEATURES.items():
        v = inputs.get(f)
        lo, hi = prof[f]
        status = "unknown" if v is None else ("within" if lo <= v <= hi else ("below" if v < lo else "above"))
        factors.append({"feature": f, "label": label, "unit": unit, "value": v,
                        "typical_min": round(lo, 1), "typical_max": round(hi, 1), "status": status})

    within = [x["label"] for x in factors if x["status"] == "within"]
    outside = [f'{x["label"]} {x["status"]} typical range' for x in factors if x["status"] in ("below", "above")]

    soils = _soil_table().get(key, {})
    total = sum(soils.values()) or 1
    share = soils.get((soil_type or "").lower(), 0) / total
    soil_compat = {
        "soil_type": soil_type,
        "level": "common" if share >= 0.3 else "occasional" if share > 0 else "not typical",
        "typical_soils": [s for s, _ in sorted(soils.items(), key=lambda kv: -kv[1])],
        "note": "Based on general Indian soil–crop associations, not a field test.",
    }

    w = [x for x in factors if x["feature"] in WEATHER_FEATURES]
    w_in = sum(x["status"] == "within" for x in w)
    weather = {
        "matched": w_in, "of": len(w),
        "level": "good" if w_in == len(w) else "partial" if w_in > 0 else "poor",
        "note": "Compared with the conditions under which this crop appears in the training data.",
    }

    summary = (f"{len(within)} of {len(factors)} inputs are within the typical training range for this crop"
               + (f"; {', '.join(outside)}." if outside else "."))
    return {"factors": factors, "summary": summary, "soil_compatibility": soil_compat,
            "weather_suitability": weather}
