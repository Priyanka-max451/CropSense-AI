"""Shared pytest fixtures for the CropSense AI backend tests."""
import io
import os
import sys

import pytest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT_DIR)
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
# Avoid PermissionError on ~/.keras/keras.json in sandboxed / CI environments
os.environ.setdefault("KERAS_HOME", os.path.join(ROOT_DIR, ".cache", "keras"))

TEST_IMG_DIR = os.path.join(ROOT_DIR, "cnn", "dataset", "test")
NON_SOIL_DIR = os.path.join(ROOT_DIR, "cnn", "dataset", "test_non_soil")

# Bengaluru (GKVK published_measured reference point) and a point well outside Karnataka.
BENGALURU = (12.9716, 77.5946)
DELHI = (28.6139, 77.2090)


@pytest.fixture
def tmp_history(tmp_path, monkeypatch):
    """Isolated SQLite history DB. Returns the path of the (absent) legacy JSON file in tmp_path."""
    from backend import history
    monkeypatch.setattr(history, "DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setattr(history, "LEGACY_JSON", str(tmp_path / "history.json"))
    monkeypatch.setattr(history, "_initialised_for", None)
    return tmp_path / "history.json"


@pytest.fixture(autouse=True)
def _isolate_state(monkeypatch, tmp_path):
    """No cross-test leakage and never touch real data: every test gets its own empty history DB,
    an empty SoilGrids cache, and rate limits off unless the test enables them."""
    from backend import environment, history
    monkeypatch.setattr(history, "DB_PATH", str(tmp_path / "isolated.db"))
    monkeypatch.setattr(history, "LEGACY_JSON", str(tmp_path / "no_legacy.json"))
    monkeypatch.setattr(history, "_initialised_for", None)
    environment._soil_cache.clear()
    try:
        from backend import main
        monkeypatch.setattr(main, "RATE_LIMITS", {"/predict": 0, "/chat": 0})
        main._hits.clear()
    except Exception:
        pass


GOOD_WEATHER = {
    "temperature": 26.0, "humidity": 70.0, "rainfall": 95.0, "rain_last_1h_mm": 0.0,
    "temperature_source": "test-weather", "rainfall_source": "test-weather",
    "rainfall_definition": "Total precipitation over the past 30 days (test)",
    "place_name": "Testville", "retrieved_at": "2026-01-01T00:00:00+00:00", "errors": [],
}
GOOD_SOIL = {"ph": 6.5, "organic_carbon_gkg": 12.0, "source": "test-soilgrids", "depth": "0-5cm",
             "retrieved_at": "2026-01-01T00:00:00+00:00", "error": None}


@pytest.fixture
def mock_env(monkeypatch):
    """Replace live weather/SoilGrids calls. Returns a dict you can mutate to simulate failures."""
    from backend import environment
    state = {"weather": dict(GOOD_WEATHER), "soil": dict(GOOD_SOIL)}

    async def fake_weather(lat, lon):
        return dict(state["weather"])

    async def fake_soil(lat, lon, retries=1):
        return dict(state["soil"])

    monkeypatch.setattr(environment, "fetch_weather", fake_weather)
    monkeypatch.setattr(environment, "fetch_soil", fake_soil)
    return state


@pytest.fixture(scope="session")
def accepted_soil_image():
    """Bytes of a real held-out soil photo that the CNN accepts, and its true class."""
    from cnn.predict_soil import predict_soil_detailed, InvalidSoilImage
    for cls in ("black", "laterite", "arid", "mountain"):
        d = os.path.join(TEST_IMG_DIR, cls)
        for name in sorted(os.listdir(d))[:10]:
            with open(os.path.join(d, name), "rb") as f:
                data = f.read()
            try:
                predict_soil_detailed(data)
                return data, cls
            except InvalidSoilImage:
                continue
    pytest.fail("No test soil image was accepted by the CNN")


@pytest.fixture(scope="session")
def non_soil_image():
    with open(os.path.join(NON_SOIL_DIR, "non_soil_foliage_green.jpg"), "rb") as f:
        return f.read()


def png_bytes(size=(200, 200), color=(120, 80, 50)):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()
