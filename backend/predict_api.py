"""
predict_api.py
──────────────
Core prediction pipeline:
  1. Soil CNN (MobileNetV2, 7 Indian soil classes)  → soil type + alternatives
  2. Weather (OpenWeatherMap → Open-Meteo)           → temperature, humidity, 30-day rainfall
  3. ISRIC SoilGrids 2.0                             → soil pH (0-5 cm)
  4. Nearest Karnataka NPK reference profile         → N, P, K (kg/ha)
  5. Random Forest (models/crop_model.pkl)           → top-3 crops
  6. Out-of-distribution check + data-derived explanations

Integrity rules
  • No fabricated inputs. If a value cannot be obtained (API down, location outside
    NPK coverage) and the user did not supply it from a soil test, the prediction is
    refused with MissingInputs listing what is needed. User-supplied values are labelled.
  • Confidence = Random Forest class probability (re-normalised over the crops shown),
    i.e. agreement among trees — NOT a probability that the crop will succeed.
"""
import asyncio
import logging
import os
import sys
import threading
from functools import lru_cache

# Ensure KERAS_HOME is set before importing TensorFlow to avoid PermissionError
# on ~/.keras/keras.json in sandboxed / CI / restricted environments.
_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("KERAS_HOME", os.path.join(_root, ".cache", "keras"))

# Import TensorFlow first to initialise OpenMP/oneDNN before scikit-learn/joblib (Windows DLL order).
import tensorflow as tf  # noqa: F401
from dotenv import load_dotenv
import joblib
import numpy as np
import pandas as pd

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT_DIR)
load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

from cnn.predict_soil import predict_soil_detailed, InvalidSoilImage, SoilProcessingError  # noqa: E402,F401
from backend.utils import root_path, crop_info  # noqa: E402,F401
from backend.npk_lookup import get_nearest_npk, NPKNotAvailable, NPK_UNIT  # noqa: E402
from backend import environment  # noqa: E402
from backend.crop_profiles import explain  # noqa: E402
from backend.input_assessment import assess_inputs  # noqa: E402

log = logging.getLogger("cropsense.predict")

ML_MODEL_PATH = root_path("models", "crop_model.pkl")
# Limit simultaneous CNN inferences: each uses several CPU threads and ~100 MB of activations.
_INFERENCE_SLOTS = threading.BoundedSemaphore(int(os.getenv("MAX_CONCURRENT_INFERENCES", "2")))


def _classify_soil(image_bytes: bytes) -> dict:
    with _INFERENCE_SLOTS:          # acquired in the worker thread, never blocks the event loop
        return predict_soil_detailed(image_bytes)
TRAINING_DATA_PATH = root_path("datasets", "Crop_recommendation_clean.csv")
FEATURE_ORDER = ["N", "P", "K", "temperature", "humidity", "ph", "rainfall", "soil_type_encoded"]

# Must match backend/create_clean_dataset.py and the CNN class order (alphabetical).
SOIL_TYPE_LABELS = {
    "alluvial": 0,
    "arid": 1,
    "black": 2,
    "laterite": 3,
    "mountain": 4,
    "red": 5,
    "yellow": 6,
}

# Fruit / tree crops hidden by default (field-crop recommendations); include_fruits=True shows them.
EXCLUDED_CLASSES = {
    "apple", "banana", "grapes", "mango", "muskmelon", "orange",
    "papaya", "pomegranate", "watermelon", "coconut",
}

DISCLAIMER = ("Decision support only. Confidence is the Random Forest's class probability (agreement among "
              "its trees), not the chance of a successful harvest. Confirm with a laboratory soil test and "
              "your local Krishi Vigyan Kendra / agriculture officer before planting.")


class MissingInputs(Exception):
    """Required model inputs could not be obtained and were not supplied by the user."""

    def __init__(self, missing: dict):
        self.missing = missing   # {feature: reason}
        super().__init__("Cannot make a reliable prediction: " +
                         "; ".join(f"{k}: {v}" for k, v in missing.items()))


# ── Models ────────────────────────────────────────────────────────────────────
_ml_model = None


def _load_ml_model():
    global _ml_model
    if _ml_model is None:
        if not os.path.exists(ML_MODEL_PATH):
            raise FileNotFoundError(f"Crop model not found at {ML_MODEL_PATH}. Run: python backend/retrain_and_evaluate.py")
        _check_model_library_version()
        _ml_model = joblib.load(ML_MODEL_PATH)
        _verify_ml_model_features(_ml_model)
    return _ml_model


def _check_model_library_version():
    """Reject model artifacts whose recorded runtime or feature order differs from this pipeline."""
    import json
    import sklearn
    meta_path = ML_MODEL_PATH.replace(".pkl", ".meta.json")
    try:
        with open(meta_path, encoding="utf-8") as f:
            metadata = json.load(f)
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"Cannot read crop model metadata at {meta_path}; retrain the crop model") from exc
    if not isinstance(metadata, dict):
        raise RuntimeError(f"Invalid crop model metadata at {meta_path}; retrain the crop model")

    saved = metadata.get("sklearn_version")
    if saved != sklearn.__version__:
        raise RuntimeError(
            f"Crop model was saved with scikit-learn {saved!r} but {sklearn.__version__} is installed; "
            "install the pinned runtime or retrain with backend/retrain_and_evaluate.py"
        )
    if metadata.get("features") != FEATURE_ORDER:
        raise RuntimeError(
            f"Crop model metadata feature order does not match the inference pipeline; "
            f"expected {FEATURE_ORDER!r}. Retrain with backend/retrain_and_evaluate.py"
        )


def _verify_ml_model_features(model):
    if not hasattr(model, "n_features_in_"):
        raise RuntimeError("Loaded ML model missing 'n_features_in_' attribute")
    if model.n_features_in_ != len(FEATURE_ORDER):
        raise RuntimeError(f"Loaded ML model expects {model.n_features_in_} features, but pipeline uses {len(FEATURE_ORDER)}")


def crop_model_status(load: bool = False) -> dict:
    st = {"path": os.path.relpath(ML_MODEL_PATH, ROOT_DIR), "file_present": os.path.exists(ML_MODEL_PATH),
          "loaded": _ml_model is not None, "error": None, "n_classes": None}
    if load and not st["loaded"] and st["file_present"]:
        try:
            _load_ml_model()
            st["loaded"] = True
        except Exception as e:
            st["error"] = f"{type(e).__name__}: {e}"
    if _ml_model is not None:
        st["n_classes"] = int(len(_ml_model.classes_))
    return st


def _soil_type_to_encoded(soil_type: str) -> int:
    if not soil_type:
        raise ValueError("No soil type available for crop prediction")
    encoded = SOIL_TYPE_LABELS.get(str(soil_type).strip().lower())
    if encoded is None:
        # The soil CNN and crop model must share one class list; a mismatch means one was retrained alone.
        raise ValueError(f"Soil type '{soil_type}' is not known to the crop model "
                         f"(expected one of {sorted(SOIL_TYPE_LABELS)}). Retrain with backend/retrain_and_evaluate.py.")
    return encoded


# ── Training distribution (for OOD checks) ────────────────────────────────────
@lru_cache(maxsize=1)
def _training_ranges() -> dict:
    units = {"N": "kg/ha", "P": "kg/ha", "K": "kg/ha", "temperature": "°C", "humidity": "%",
             "ph": "pH", "rainfall": "mm"}
    df = pd.read_csv(TRAINING_DATA_PATH)
    return {f: {"min": round(float(df[f].min()), 2), "max": round(float(df[f].max()), 2), "unit": u}
            for f, u in units.items()}


TRAINING_FEATURE_RANGES = _training_ranges()


def detect_out_of_distribution_features(N, P, K, temp, humidity, ph, rainfall) -> dict:
    """Flags features outside the training data range. Never clips or alters values."""
    values = {"N": N, "P": P, "K": K, "temperature": temp, "humidity": humidity, "ph": ph, "rainfall": rainfall}
    ranges = TRAINING_FEATURE_RANGES
    all_ood = [f for f, v in values.items() if v < ranges[f]["min"] or v > ranges[f]["max"]]
    npk_ood = [f for f in ("N", "P", "K") if f in all_ood]
    warning = None
    if all_ood:
        parts = [f'{f}={values[f]:g} (training range {ranges[f]["min"]:g}–{ranges[f]["max"]:g} {ranges[f]["unit"]})'
                 for f in all_ood]
        warning = ("Some inputs are outside the range seen in training: " + "; ".join(parts) +
                   ". The model is extrapolating, so treat these recommendations with extra caution.")
        if npk_ood:
            warning += (" Note: the training data's N/P/K values and soil-test 'available nutrient' values "
                        "are not guaranteed to be on the same scale (see docs/KNOWN_LIMITATIONS.md).")
    return {
        "npk_out_of_training_range": bool(npk_ood),
        "npk_ood_features": npk_ood,
        "all_ood_features": all_ood,
        "training_ranges": ranges,
        "ood_warning": warning,
    }


# ── Crop model ────────────────────────────────────────────────────────────────
def _predict_crops(N, P, K, temp, humidity, ph, rainfall, soil_type_encoded, latitude=None, longitude=None,
                   include_fruits: bool = False):
    """Top-3 crops as (name, conditional_probability, raw_probability), sorted descending."""
    model = _load_ml_model()
    feat = pd.DataFrame([[N, P, K, temp, humidity, ph, rainfall, soil_type_encoded]], columns=FEATURE_ORDER).values
    proba = model.predict_proba(feat)[0]
    # Hidden fruit classes would otherwise deflate visible scores; show P(crop | crop is eligible).
    eligible = np.array([include_fruits or c.lower() not in EXCLUDED_CLASSES for c in model.classes_])
    mass = float(proba[eligible].sum())
    cond = np.where(eligible, proba, 0.0) / mass if mass > 0 else proba
    top = np.argsort(cond)[::-1][:3]
    return [(model.classes_[i], float(cond[i]), float(proba[i])) for i in top]


def _confidence_level(p: float):
    if p >= 0.50:
        return "strong", "Strong match"
    if p >= 0.20:
        return "moderate", "Moderate match"
    return "low", "Low match"


# ── Main pipeline ─────────────────────────────────────────────────────────────
async def predict_crop(image_bytes: bytes, latitude: float, longitude: float, include_fruits: bool = False,
                       overrides: dict = None) -> dict:
    """
    overrides: optional user-supplied soil-test values {N, P, K, ph} (from a Soil Health Card / lab report).
    They replace looked-up values and are labelled as user-supplied.
    """
    overrides = {k: float(v) for k, v in (overrides or {}).items() if v is not None}

    # 1. Soil type (CPU-bound TensorFlow → worker thread so the event loop stays responsive)
    soil = await asyncio.to_thread(_classify_soil, image_bytes)
    soil_type = soil["soil_type"]

    # 2-3. Weather and soil pH, concurrently
    need_ph = "ph" not in overrides
    weather, soil_props = await asyncio.gather(
        environment.fetch_weather(latitude, longitude),
        environment.fetch_soil(latitude, longitude) if need_ph else asyncio.sleep(0, result=None),
    )

    # 4. NPK
    npk_info, npk_error = None, None
    if {"N", "P", "K"} <= overrides.keys():
        npk_info = {"N": overrides["N"], "P": overrides["P"], "K": overrides["K"], "unit": NPK_UNIT,
                    "district": None, "reference_place": None, "distance_km": None,
                    "source_type": "user_soil_test", "is_measured": True,
                    "source_note": "Entered by the user from a soil test report", "label": "User-supplied soil test"}
    else:
        try:
            npk_info = await asyncio.to_thread(get_nearest_npk, latitude, longitude)
            for k in ("N", "P", "K"):
                if k in overrides:
                    npk_info[k] = overrides[k]
                    npk_info["source_note"] += f"; {k} entered by the user"
        except NPKNotAvailable as e:
            npk_error = str(e)

    ph = overrides.get("ph", soil_props["ph"] if soil_props else None)
    ph_source = "Entered by the user (soil test)" if "ph" in overrides else (soil_props or {}).get("source")

    missing = {}
    if weather["temperature"] is None or weather["humidity"] is None:
        missing["temperature/humidity"] = "Weather services unavailable (" + "; ".join(weather["errors"]) + ")"
    if weather["rainfall"] is None:
        missing["rainfall"] = "30-day rainfall unavailable (" + "; ".join(weather["errors"]) + ")"
    if ph is None:
        missing["ph"] = (soil_props or {}).get("error") or "SoilGrids unavailable"
    if npk_info is None:
        missing["N/P/K"] = npk_error or "No NPK reference available"
    if missing:
        raise MissingInputs(missing)

    N, P, K = npk_info["N"], npk_info["P"], npk_info["K"]
    temp, humidity, rainfall = weather["temperature"], weather["humidity"], weather["rainfall"]
    ood = detect_out_of_distribution_features(N, P, K, temp, humidity, ph, rainfall)
    soil_type_encoded = _soil_type_to_encoded(soil_type)

    inputs = {"N": N, "P": P, "K": K, "temperature": temp, "humidity": humidity, "ph": ph, "rainfall": rainfall}

    # Feature compatibility layer: where each input came from and how it compares with training data.
    npk_kind = npk_info.get("source_type")
    npk_detail = npk_info.get("source_note")
    if npk_info.get("reference_place"):
        npk_detail = f'{npk_info["reference_place"]}, {npk_info["district"]} ({npk_info["distance_km"]} km): {npk_detail}'
    sources = {k: ({"kind": "user_soil_test", "detail": "Entered by you"} if k in overrides
                   else {"kind": npk_kind, "detail": npk_detail}) for k in ("N", "P", "K")}
    sources["ph"] = ({"kind": "user_soil_test", "detail": "Entered by you"} if "ph" in overrides
                     else {"kind": "modelled_estimate", "detail": ph_source})
    sources["temperature"] = sources["humidity"] = {"kind": "live_observation", "detail": weather["temperature_source"]}
    sources["rainfall"] = {"kind": "aggregated_observation", "detail": weather["rainfall_definition"]}
    assessment = assess_inputs(inputs, sources, TRAINING_FEATURE_RANGES)

    top = _predict_crops(N, P, K, temp, humidity, ph, rainfall, soil_type_encoded, include_fruits=include_fruits)
    crops = []
    for name, p, raw in top:
        level, label = _confidence_level(round(p, 3))
        crops.append({
            "name": name.title(),
            "confidence": round(p, 3),
            "raw_model_probability": round(raw, 3),
            "confidence_level": level,
            "match_strength": label,
            **crop_info(name),
            "explanation": explain(name, inputs, soil_type),
        })
    log.info("prediction lat=%.4f lon=%.4f soil=%s status=%s top=%s", latitude, longitude, soil_type,
             assessment["status"], [c["name"] for c in crops])
    blocked = assessment["status"] == "blocked"

    warnings = [assessment["message"]] if assessment["status"] in ("qualified", "blocked") else []
    if soil["low_confidence"]:
        warnings.append(f"Soil photo classification is uncertain ({soil['confidence']:.0%}). "
                        "Check the alternatives shown or retake the photo in daylight.")
    if ood["ood_warning"]:
        warnings.append(ood["ood_warning"])
    if not npk_info.get("is_measured"):
        warnings.append(f"N/P/K are a regional proxy ({npk_info['source_note']}), not a measurement of your field.")
    if crops and crops[0]["confidence"] < 0.20:
        warnings.append("No crop received a clear majority from the model; recommendations are weak.")

    location = weather.get("place_name") or (f"{npk_info['reference_place']} area" if npk_info.get("reference_place")
                                             else f"{latitude:.4f}, {longitude:.4f}")
    return {
        "success": True,
        "location": location,
        "latitude": latitude,
        "longitude": longitude,
        # soil
        "soil_type": soil_type.title(),
        "soil_type_encoded": soil_type_encoded,
        "soil_confidence": soil["confidence"],
        "soil_low_confidence": soil["low_confidence"],
        "soil_alternatives": [{"soil_type": a["soil_type"].title(), "probability": a["probability"]}
                              for a in soil["alternatives"]],
        "soil_explanation": soil["explanation"],
        # weather
        "temperature": round(temp, 1),
        "humidity": round(humidity, 1),
        "rainfall": round(rainfall, 1),
        "rainfall_definition": weather["rainfall_definition"],
        "rain_last_1h_mm": weather["rain_last_1h_mm"],
        "rain_forecast_7d_mm": weather.get("rain_forecast_7d_mm"),
        "rain_forecast_definition": weather.get("rain_forecast_definition"),
        "weather_source": weather["temperature_source"],
        "rainfall_source": weather["rainfall_source"],
        "weather_retrieved_at": weather["retrieved_at"],
        "weather_warnings": weather["errors"],
        # soil chemistry
        "ph": round(ph, 2),
        "ph_source": ph_source,
        "ph_is_user_supplied": "ph" in overrides,
        "ph_is_fallback": False,
        "ph_depth": environment.SOIL_DEPTH if "ph" not in overrides else None,
        "organic_carbon": (soil_props or {}).get("organic_carbon_gkg"),
        "organic_carbon_unit": "g/kg",
        "soil_retrieved_at": (soil_props or {}).get("retrieved_at"),
        "soil_from_cache": (soil_props or {}).get("from_cache", False),
        # NPK
        "N": round(N, 1), "P": round(P, 1), "K": round(K, 1),
        "npk_unit": npk_info["unit"],
        "npk_district": npk_info.get("district"),
        "npk_reference_place": npk_info.get("reference_place"),
        "npk_distance_km": npk_info.get("distance_km"),
        "npk_source_type": npk_info.get("source_type"),
        "npk_is_measured": npk_info.get("is_measured"),
        "npk_source_note": npk_info.get("source_note"),
        # OOD
        **ood,
        "feature_order": FEATURE_ORDER,
        "feature_vector": [round(N, 1), round(P, 1), round(K, 1), round(temp, 1), round(humidity, 1),
                           round(ph, 2), round(rainfall, 1), soil_type_encoded],
        # compatibility layer
        "input_assessment": assessment,
        "recommendation_status": assessment["status"],
        # recommendations (withheld when blocked; the raw ranking is kept separately and clearly labelled)
        "crops": [] if blocked else crops,
        "unvalidated_crops": crops if blocked else [],
        "include_fruits": include_fruits,
        "top_confidence_level": "low" if blocked or not crops else crops[0]["confidence_level"],
        "is_low_confidence": blocked or not crops or crops[0]["confidence"] < 0.20,
        "warnings": warnings,
        "disclaimer": DISCLAIMER,
    }


# Backwards-compatible helper used by audit scripts.
async def _fetch_weather(lat: float, lon: float):
    w = await environment.fetch_weather(lat, lon)
    return w["temperature"], w["humidity"], w["rainfall"], w.get("place_name") or "Unknown"
