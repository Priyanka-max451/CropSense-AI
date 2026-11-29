"""Unit tests: NPK lookup, OOD detection, crop model, explanations, history, environment parsing, CNN."""
import asyncio
import json
import math

import httpx
import numpy as np
import pytest

from tests.conftest import BENGALURU, DELHI


# ── NPK lookup ────────────────────────────────────────────────────────────────
def test_haversine_known_distance():
    from backend.npk_lookup import _haversine_km
    # Bengaluru → Mysuru is ~128 km great-circle.
    d = _haversine_km(12.9716, 77.5946, 12.2958, 76.6394)
    assert 120 < d < 135
    assert _haversine_km(10, 10, 10, 10) == 0


def test_npk_measured_reference_point():
    from backend.npk_lookup import get_nearest_npk
    r = get_nearest_npk(*BENGALURU)
    assert r["source_type"] == "published_measured" and r["is_measured"] is True
    assert r["distance_km"] < 1
    assert r["unit"].startswith("kg/ha")
    assert {"N", "P", "K"} <= r.keys()


def test_npk_proxy_is_labelled_as_proxy():
    from backend.npk_lookup import get_nearest_npk
    r = get_nearest_npk(13.241, 77.711)          # Devanahalli (regional proxy row)
    assert r["source_type"] == "regional_proxy"
    assert r["is_measured"] is False
    assert "proxy" in r["label"].lower()


def test_npk_unknown_location_is_not_silently_defaulted():
    from backend.npk_lookup import get_nearest_npk, NPKNotAvailable
    with pytest.raises(NPKNotAvailable) as e:
        get_nearest_npk(*DELHI)
    assert "Karnataka" in str(e.value)


def test_npk_statewide_fallback_row_is_never_matched():
    from backend.npk_lookup import get_nearest_npk
    # The 'Statewide fallback' placeholder sits at 15.3173, 75.7139; a query there must
    # return a real reference place, not the placeholder.
    r = get_nearest_npk(15.3173, 75.7139, max_distance_km=500)
    assert r["source_type"] != "fallback"
    assert r["reference_place"] != "Statewide fallback"


def test_npk_invalid_coordinates():
    from backend.npk_lookup import get_nearest_npk
    with pytest.raises(ValueError):
        get_nearest_npk(123, 0)


# ── OOD detection ─────────────────────────────────────────────────────────────
def test_ood_in_range_has_no_warning():
    from backend.predict_api import detect_out_of_distribution_features
    r = detect_out_of_distribution_features(50, 50, 50, 25, 70, 6.5, 100)
    assert r["all_ood_features"] == [] and r["ood_warning"] is None


def test_ood_flags_without_clipping():
    from backend.predict_api import detect_out_of_distribution_features, TRAINING_FEATURE_RANGES
    r = detect_out_of_distribution_features(300, 50, 400, 25, 70, 6.5, 0)
    assert r["npk_out_of_training_range"] is True
    assert set(r["npk_ood_features"]) == {"N", "K"}
    assert "rainfall" in r["all_ood_features"]
    assert "300" in r["ood_warning"]                      # the real value is reported, not a clipped one
    assert TRAINING_FEATURE_RANGES["N"]["max"] < 300


def test_training_ranges_match_dataset():
    import pandas as pd
    from backend.predict_api import TRAINING_FEATURE_RANGES, TRAINING_DATA_PATH
    df = pd.read_csv(TRAINING_DATA_PATH)
    assert math.isclose(TRAINING_FEATURE_RANGES["rainfall"]["max"], round(df["rainfall"].max(), 2))


# ── Crop model ────────────────────────────────────────────────────────────────
def test_crop_model_schema():
    import sklearn
    from backend.predict_api import _load_ml_model, FEATURE_ORDER, ML_MODEL_PATH, SOIL_TYPE_LABELS
    m = _load_ml_model()
    assert m.n_features_in_ == len(FEATURE_ORDER) == 8
    assert FEATURE_ORDER[-1] == "soil_type_encoded"
    assert len(m.classes_) == 23
    with open(ML_MODEL_PATH.replace(".pkl", ".meta.json"), encoding="utf-8") as f:
        metadata = json.load(f)
    assert metadata["sklearn_version"] == sklearn.__version__
    assert metadata["features"] == FEATURE_ORDER
    from backend.create_clean_dataset import SOIL_TYPE_MAPPING
    assert SOIL_TYPE_LABELS == SOIL_TYPE_MAPPING


def test_crop_model_metadata_rejects_runtime_or_feature_mismatch(tmp_path, monkeypatch):
    import sklearn
    from backend import predict_api
    path = tmp_path / "crop_model.pkl"
    metadata_path = path.with_suffix(".meta.json")
    monkeypatch.setattr(predict_api, "ML_MODEL_PATH", str(path))
    metadata_path.write_text(json.dumps({
        "sklearn_version": "0.0",
        "features": predict_api.FEATURE_ORDER,
    }), encoding="utf-8")
    with pytest.raises(RuntimeError, match="scikit-learn"):
        predict_api._check_model_library_version()
    metadata_path.write_text(json.dumps({
        "sklearn_version": sklearn.__version__,
        "features": list(reversed(predict_api.FEATURE_ORDER)),
    }), encoding="utf-8")
    with pytest.raises(RuntimeError, match="feature order"):
        predict_api._check_model_library_version()


def test_training_script_exports_compatibility_metadata(tmp_path):
    import pandas as pd
    import sklearn
    from backend.train_model import FEATURES, train_crop_model

    data = pd.DataFrame(
        [{**{feature: float(i + offset) for i, feature in enumerate(FEATURES)},
          "label": label}
         for label, offset in (("crop_a", 1), ("crop_b", 2))
         for _ in range(10)]
    )
    csv_path = tmp_path / "training.csv"
    model_path = tmp_path / "crop_model.pkl"
    data.to_csv(csv_path, index=False)
    train_crop_model(str(csv_path), str(model_path))
    metadata = json.loads(model_path.with_suffix(".meta.json").read_text(encoding="utf-8"))
    assert metadata["sklearn_version"] == sklearn.__version__
    assert metadata["features"] == FEATURES
    assert metadata["n_classes"] == 2


def test_soil_labels_match_cnn_classes():
    from backend.predict_api import SOIL_TYPE_LABELS
    from cnn.predict_soil import SOIL_CLASSES
    assert sorted(SOIL_TYPE_LABELS, key=SOIL_TYPE_LABELS.get) == SOIL_CLASSES


def test_unknown_soil_type_raises():
    from backend.predict_api import _soil_type_to_encoded
    with pytest.raises(ValueError):
        _soil_type_to_encoded("loamy")


@pytest.mark.parametrize("include_fruits", [False, True])
def test_top3_sorted_and_probabilities_genuine(include_fruits):
    from backend.predict_api import _predict_crops, _load_ml_model, EXCLUDED_CLASSES
    top = _predict_crops(80, 40, 40, 25, 80, 6.5, 200, 0, include_fruits=include_fruits)
    assert len(top) == 3
    probs = [p for _, p, _ in top]
    assert probs == sorted(probs, reverse=True)
    assert all(0 <= p <= 1 for p in probs)
    # Raw probability equals the model's own predict_proba value for that class.
    m = _load_ml_model()
    raw = m.predict_proba(np.array([[80, 40, 40, 25, 80, 6.5, 200, 0]]))[0]
    for name, _, r in top:
        assert math.isclose(r, raw[list(m.classes_).index(name)], rel_tol=1e-9)
    if not include_fruits:
        assert not any(n.lower() in EXCLUDED_CLASSES for n, _, _ in top)


def test_rice_like_inputs_recommend_rice():
    from backend.predict_api import _predict_crops
    # Typical rice row from the training data: high humidity and rain, alluvial soil.
    top = _predict_crops(80, 45, 40, 24, 82, 6.4, 230, 0)
    assert top[0][0] == "rice"


# ── Explanations ──────────────────────────────────────────────────────────────
def test_explanation_compares_with_training_ranges():
    from backend.crop_profiles import explain
    e = explain("Rice", {"N": 80, "P": 45, "K": 40, "temperature": 24, "humidity": 82, "ph": 6.4, "rainfall": 230},
                "alluvial")
    assert e["soil_compatibility"]["level"] == "common"
    assert len(e["factors"]) == 7
    assert all(f["status"] in ("within", "below", "above") for f in e["factors"])
    e2 = explain("Rice", {"N": 80, "P": 45, "K": 40, "temperature": 24, "humidity": 82, "ph": 6.4, "rainfall": 5},
                 "arid")
    rain = next(f for f in e2["factors"] if f["feature"] == "rainfall")
    assert rain["status"] == "below"
    assert e2["soil_compatibility"]["level"] == "not typical"


def test_crop_info_has_no_invented_yield_or_price():
    from backend.utils import crop_info
    rice, apple = crop_info("rice"), crop_info("apple")
    assert rice["yield"] is None and apple["yield"] is None
    assert rice["msp"]["unit"] == "₹/quintal" and "Minimum Support Price" in rice["msp"]["kind"]
    assert rice["msp"]["season"] and rice["msp"]["source"]
    assert apple["msp"] is None
    assert "profit" not in rice and "price" not in rice


# ── History ───────────────────────────────────────────────────────────────────
def _fake_result(crop="Rice", soil="Black", loc="Mysuru"):
    return {"location": loc, "latitude": 12.3, "longitude": 76.6, "soil_type": soil, "soil_confidence": 0.9,
            "N": 100, "P": 40, "K": 200, "ph": 6.5, "temperature": 25, "humidity": 70, "rainfall": 90,
            "ood_warning": "x", "warnings": ["w"], "npk_source_type": "regional_proxy",
            "crops": [{"name": crop, "confidence": 0.6, "confidence_level": "strong", "season": "Kharif",
                       "water_need": "High", "explanation": {"big": "dropped"}}]}


def test_history_save_filter_sort_delete(tmp_history):
    from backend import history
    a = history.save_prediction(_fake_result("Rice", "Black", "Mysuru"), "../../etc/passwd")
    b = history.save_prediction(_fake_result("Cotton", "Red", "Dharwad"), "b.jpg")
    assert a["id"] != b["id"]
    assert a["image_name"] == "passwd"                      # path components stripped
    assert "explanation" not in a["crops"][0]
    assert a["npk_source_type"] == "regional_proxy" and a["warnings"] == ["w"]
    assert [p["id"] for p in history.get_history()] == [b["id"], a["id"]]
    assert [p["id"] for p in history.get_history(sort="date_asc")] == [a["id"], b["id"]]
    assert [p["crops"][0]["name"] for p in history.get_history(sort="crop")] == ["Cotton", "Rice"]
    assert [p["id"] for p in history.get_history(crop="rice")] == [a["id"]]
    assert [p["id"] for p in history.get_history(soil_type_filter="red")] == [b["id"]]
    assert [p["id"] for p in history.get_history(search="mys")] == [a["id"]]
    assert history.get_stats()["total_predictions"] == 2
    assert history.delete_prediction(a["id"]) is True
    assert history.delete_prediction(a["id"]) is False
    assert history.clear_history() == 1
    assert history.get_history() == []


def test_history_survives_restart(tmp_history):
    """Records live in SQLite, so a fresh 'process' (re-initialised module state) still sees them."""
    from backend import history
    rec = history.save_prediction(_fake_result())
    history._initialised_for = None
    assert history.get_prediction_by_id(rec["id"])["location"] == "Mysuru"


def test_legacy_json_is_migrated_and_preserved(tmp_history):
    from backend import history
    legacy = [{"id": "2025-01-01T10:00:00", "location": "Old place", "soil_type": "Black",
               "crops": [{"name": "Cotton", "confidence": 0.5}]},
              1, "junk", {"no_id": True}]
    tmp_history.write_text(json.dumps(legacy), encoding="utf-8")
    items = history.get_history()
    assert [p["id"] for p in items] == ["2025-01-01T10:00:00"]       # malformed records skipped
    assert items[0]["timestamp"] == "2025-01-01T10:00:00"           # legacy id used as timestamp
    assert not tmp_history.exists()
    assert len(list(tmp_history.parent.glob("history.migrated-*.json"))) == 1   # original kept
    assert history.get_history(crop="cotton")[0]["location"] == "Old place"


def test_corrupted_legacy_json_does_not_crash(tmp_history):
    from backend import history
    tmp_history.write_text("{ not json", encoding="utf-8")
    assert history.get_history() == []
    assert len(list(tmp_history.parent.glob("history.corrupt-*.json"))) == 1
    history.save_prediction(_fake_result())
    assert history.get_stats()["total_predictions"] == 1


def test_unreadable_db_row_is_skipped(tmp_history):
    import sqlite3
    from backend import history
    history.save_prediction(_fake_result())
    conn = sqlite3.connect(history.DB_PATH)
    with conn:
        conn.execute("INSERT INTO predictions VALUES ('bad','2030-01-01','x','','','||','{broken')")
    conn.close()
    assert len(history.get_history()) == 1


# ── Input compatibility layer ─────────────────────────────────────────────────
def _ranges():
    from backend.predict_api import TRAINING_FEATURE_RANGES
    return TRAINING_FEATURE_RANGES


def _vals(**kw):
    v = {"N": 80, "P": 45, "K": 40, "temperature": 24, "humidity": 80, "ph": 6.5, "rainfall": 150}
    v.update(kw)
    return v


@pytest.mark.parametrize("vals,status", [
    (_vals(), "supported"),
    (_vals(N=165), "caution"),                 # just above the 153.8 maximum
    (_vals(N=202, K=347), "qualified"),        # Dharwad reference profile
    (_vals(N=369.7), "blocked"),               # Hassan profile: > 1 training-range width beyond
    (_vals(N=250, K=390, rainfall=1), "qualified"),
    (_vals(N=250, K=390, P=250), "blocked"),   # three severe deviations
])
def test_assessment_status(vals, status):
    from backend.input_assessment import assess_inputs
    a = assess_inputs(vals, {}, _ranges())
    assert a["status"] == status, a["features"]
    assert {f["feature"]: f["value"] for f in a["features"]} == vals     # values never altered


def test_assessment_records_sources():
    from backend.input_assessment import assess_inputs
    src = {"N": {"kind": "regional_proxy", "detail": "copied from Hassan"}, "ph": {"kind": "user_soil_test"}}
    a = assess_inputs(_vals(), src, _ranges())
    n = next(f for f in a["features"] if f["feature"] == "N")
    assert n["source_kind"] == "regional_proxy" and "proxy" in n["source_label"].lower()
    assert a["inputs_by_source"]["user_soil_test"] == ["ph"]


# ── Environment (mocked HTTP) ─────────────────────────────────────────────────
def _patch_http(monkeypatch, handler):
    from backend import environment
    real = httpx.AsyncClient
    monkeypatch.setattr(environment.httpx, "AsyncClient",
                        lambda **kw: real(transport=httpx.MockTransport(handler), **kw))


def _open_meteo_payload(rain_per_day=2.0, days=30):
    import datetime as dt
    start = dt.date(2026, 1, 1)
    times = [(start + dt.timedelta(days=i)).isoformat() for i in range(days + 7)]   # 30 past + today + 6 future
    today = times[days]
    sums = [rain_per_day] * days + [5.0] * 7
    return {"current": {"time": today + "T10:00", "temperature_2m": 27.5, "relative_humidity_2m": 65},
            "daily": {"time": times, "precipitation_sum": sums}}


def test_weather_uses_30_day_rainfall_not_hourly(monkeypatch):
    """Past 30 days → model input; today + 6 days → forecast (display only); OpenWeather 1 h → current."""
    from backend import environment
    monkeypatch.setenv("OPENWEATHER_API_KEY", "dummy")

    def handler(req):
        if "openweathermap" in req.url.host:
            return httpx.Response(200, json={"main": {"temp": 30.0, "humidity": 50}, "rain": {"1h": 0.4}, "name": "X"})
        return httpx.Response(200, json=_open_meteo_payload(2.0))
    _patch_http(monkeypatch, handler)
    w = asyncio.run(environment.fetch_weather(12.9, 77.6))
    assert w["temperature"] == 30.0 and w["temperature_source"].startswith("OpenWeatherMap")
    assert w["rainfall"] == 60.0                      # 30 past days × 2 mm (today excluded)
    assert w["rain_forecast_7d_mm"] == 35.0           # today + 6 days × 5 mm, reported separately
    assert w["rain_last_1h_mm"] == 0.4
    assert "30 days" in w["rainfall_definition"]
    assert w["retrieved_at"]


def test_weather_invalid_key_falls_back_to_open_meteo(monkeypatch):
    from backend import environment
    monkeypatch.setenv("OPENWEATHER_API_KEY", "bad")

    def handler(req):
        if "openweathermap" in req.url.host:
            return httpx.Response(401, json={"message": "Invalid API key"})
        return httpx.Response(200, json=_open_meteo_payload(1.0))
    _patch_http(monkeypatch, handler)
    w = asyncio.run(environment.fetch_weather(12.9, 77.6))
    assert w["temperature"] == 27.5 and w["temperature_source"].startswith("Open-Meteo")
    assert any("401" in e for e in w["errors"])


def test_weather_total_failure_returns_none_not_fabricated(monkeypatch):
    from backend import environment
    monkeypatch.delenv("OPENWEATHER_API_KEY", raising=False)
    monkeypatch.delenv("OPENWEATHER_KEY", raising=False)

    def handler(req):
        raise httpx.ConnectTimeout("timeout", request=req)
    _patch_http(monkeypatch, handler)
    w = asyncio.run(environment.fetch_weather(12.9, 77.6))
    assert w["temperature"] is None and w["humidity"] is None and w["rainfall"] is None
    assert any("timed out" in e for e in w["errors"])


def test_weather_rate_limited(monkeypatch):
    from backend import environment
    monkeypatch.setenv("OPENWEATHER_API_KEY", "k")

    def handler(req):
        return httpx.Response(429, json={}) if "openweathermap" in req.url.host else httpx.Response(500)
    _patch_http(monkeypatch, handler)
    w = asyncio.run(environment.fetch_weather(12.9, 77.6))
    assert w["temperature"] is None
    assert any("429" in e for e in w["errors"])


def test_soilgrids_ph_conversion(monkeypatch):
    from backend import environment
    payload = {"properties": {"layers": [
        {"name": "phh2o", "depths": [{"label": "0-5cm", "values": {"mean": 68}}]},
        {"name": "soc", "depths": [{"label": "0-5cm", "values": {"mean": 154}}]}]}}
    _patch_http(monkeypatch, lambda req: httpx.Response(200, json=payload))
    s = asyncio.run(environment.fetch_soil(15.5, 75.1))
    assert s["ph"] == 6.8 and s["organic_carbon_gkg"] == 15.4 and s["depth"] == "0-5cm"


def test_soilgrids_cache_only_keeps_successes(monkeypatch):
    from backend import environment
    calls = {"n": 0}
    payload = {"properties": {"layers": [{"name": "phh2o", "depths": [{"label": "0-5cm", "values": {"mean": 70}}]}]}}

    def handler(req):
        calls["n"] += 1
        return httpx.Response(200, json=payload)
    _patch_http(monkeypatch, handler)
    a = asyncio.run(environment.fetch_soil(15.5, 75.1))
    b = asyncio.run(environment.fetch_soil(15.5001, 75.1001))       # same ~100 m cell
    assert a["ph"] == b["ph"] == 7.0 and calls["n"] == 1 and b["from_cache"] is True


def test_soilgrids_timeout_returns_none(monkeypatch):
    from backend import environment

    async def no_sleep(_):
        return None
    monkeypatch.setattr(environment.asyncio, "sleep", no_sleep)

    def handler(req):
        raise httpx.ReadTimeout("slow", request=req)
    _patch_http(monkeypatch, handler)
    s = asyncio.run(environment.fetch_soil(15.5, 75.1))
    assert s["ph"] is None and "timed out" in s["error"]


def test_soilgrids_null_values(monkeypatch):
    from backend import environment
    payload = {"properties": {"layers": [{"name": "phh2o", "depths": [{"label": "0-5cm", "values": {"mean": None}}]}]}}
    _patch_http(monkeypatch, lambda req: httpx.Response(200, json=payload))
    s = asyncio.run(environment.fetch_soil(12.97, 77.59))
    assert s["ph"] is None and "no pH" in s["error"]


# ── CNN ───────────────────────────────────────────────────────────────────────
@pytest.mark.slow
def test_cnn_inference_returns_alternatives(accepted_soil_image):
    from cnn.predict_soil import predict_soil_detailed, SOIL_CLASSES
    data, _ = accepted_soil_image
    r = predict_soil_detailed(data)
    assert r["soil_type"] in SOIL_CLASSES
    assert 0 < r["confidence"] <= 1
    assert len(r["alternatives"]) == 2 and all(a["soil_type"] != r["soil_type"] for a in r["alternatives"])
    assert math.isclose(sum(r["probabilities"].values()), 1.0, abs_tol=0.01)


@pytest.mark.slow
def test_cnn_rejects_non_soil(non_soil_image):
    from cnn.predict_soil import predict_soil_detailed, InvalidSoilImage
    with pytest.raises(InvalidSoilImage):
        predict_soil_detailed(non_soil_image)


def test_cnn_rejects_corrupted_bytes():
    from cnn.predict_soil import predict_soil_detailed, InvalidSoilImage
    with pytest.raises(InvalidSoilImage, match="could not be read"):
        predict_soil_detailed(b"\xff\xd8\xff" + b"garbage" * 100)


def test_cnn_preprocessing_matches_training():
    """Inference preprocessing must equal train_cnn._load_rgb_224 (centre crop → 224 LANCZOS)."""
    import io
    from PIL import Image
    from cnn.predict_soil import _preprocess_image
    import tensorflow as tf
    img = Image.new("RGB", (400, 300))
    for x in range(400):
        for y in range(0, 300, 7):
            img.putpixel((x, y), (x % 256, y % 256, 100))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    arr, _ = _preprocess_image(buf.getvalue())
    # Same steps as cnn/train_cnn.py
    m = min(img.size)
    left, top = (img.size[0] - m) // 2, (img.size[1] - m) // 2
    ref = np.array(img.crop((left, top, left + m, top + m)).resize((224, 224), Image.Resampling.LANCZOS), dtype=np.float32)
    ref = tf.keras.applications.mobilenet_v2.preprocess_input(ref)
    assert arr.shape == (224, 224, 3)
    assert np.allclose(arr, ref)
