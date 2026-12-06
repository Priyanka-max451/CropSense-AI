"""API tests through FastAPI's TestClient. External weather/SoilGrids calls are mocked; models are real."""
import pytest
from fastapi.testclient import TestClient

from tests.conftest import BENGALURU, DELHI, png_bytes


@pytest.fixture(scope="module")
def client():
    from backend.main import app
    with TestClient(app) as c:
        yield c


def _post(client, data_bytes, lat=BENGALURU[0], lon=BENGALURU[1], ctype="image/jpeg", name="soil.jpg", **form):
    fields = {"latitude": str(lat), "longitude": str(lon), **{k: str(v) for k, v in form.items()}}
    return client.post("/predict", files={"image": (name, data_bytes, ctype)}, data=fields)


# ── Health ────────────────────────────────────────────────────────────────────
def test_root_and_health(client):
    assert client.get("/").json()["status"] == "ok"
    from backend.predict_api import _load_ml_model
    from cnn.predict_soil import _load as _load_soil
    _load_ml_model()
    _load_soil()
    response = client.get("/health")
    assert response.status_code == 200
    h = response.json()
    assert h["status"] == "ok"
    assert h["crop_model"]["file_present"] is True
    assert h["crop_model"]["loaded"] is True
    assert h["soil_model"]["available"] is True
    assert h["soil_model"]["loaded"] is True
    assert len(h["soil_model"]["classes"]) == 7
    # Only a boolean about the key, never the key itself.
    assert isinstance(h["external_services"]["openweather_api_key_configured"], bool)


def test_health_is_unavailable_until_models_are_ready(client, monkeypatch):
    from backend import main
    monkeypatch.setattr(main, "crop_model_status", lambda: {"loaded": False, "error": None})
    monkeypatch.setattr(main, "soil_model_status", lambda: {"loaded": False, "error": None})
    monkeypatch.setattr(main.history, "health", lambda: {"ok": True})

    response = client.get("/health")

    assert response.status_code == 503
    assert response.json()["status"] == "degraded"


def test_health_is_ok_when_models_and_history_are_ready(client, monkeypatch):
    from backend import main
    monkeypatch.setattr(main, "crop_model_status", lambda: {"loaded": True, "error": None})
    monkeypatch.setattr(main, "soil_model_status", lambda: {"loaded": True, "error": None})
    monkeypatch.setattr(main.history, "health", lambda: {"ok": True})

    response = client.get("/health")
    body = response.json()

    assert response.status_code == 200
    assert body["status"] == "ok"
    assert body["crop_model"]["loaded"] is True
    assert body["soil_model"]["loaded"] is True
    assert body["history_store"]["ok"] is True


def test_cors_allows_frontend_origin_only(client):
    ok = client.options("/health", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:3000"
    assert ok.headers.get("access-control-allow-credentials") == "true"
    bad = client.options("/health", headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "GET"})
    assert bad.headers.get("access-control-allow-origin") is None


# ── Invalid requests ──────────────────────────────────────────────────────────
def test_missing_fields(client):
    r = client.post("/predict", data={"latitude": "12"})
    assert r.status_code == 422 and r.json()["code"] == "invalid_request"


def test_invalid_coordinates(client, accepted_soil_image):
    r = _post(client, accepted_soil_image[0], lat=123)
    assert r.status_code == 422 and r.json()["success"] is False


def test_unsupported_content_type(client):
    r = _post(client, b"GIF89a....", ctype="image/gif", name="x.gif")
    assert r.status_code == 415 and r.json()["code"] == "unsupported_format"


def test_content_not_matching_declared_type(client):
    r = _post(client, b"<html>not an image</html>", ctype="image/jpeg")
    assert r.status_code == 415


def test_file_too_large(client, monkeypatch):
    from backend import main
    monkeypatch.setattr(main, "MAX_UPLOAD_BYTES", 1000)
    r = _post(client, png_bytes((600, 600)), ctype="image/png", name="big.png")
    assert r.status_code == 413 and r.json()["code"] == "file_too_large"


def test_corrupted_image(client, mock_env):
    r = _post(client, b"\xff\xd8\xff" + b"\x00garbage" * 200)
    assert r.status_code == 400 and r.json()["code"] == "invalid_image"


def test_non_soil_image_rejected(client, mock_env, non_soil_image):
    r = _post(client, non_soil_image)
    assert r.status_code == 400
    assert r.json()["code"] in ("non_soil_image", "low_confidence")


# ── Valid prediction ──────────────────────────────────────────────────────────
def test_valid_prediction(client, mock_env, tmp_history, accepted_soil_image):
    r = _post(client, accepted_soil_image[0], location_name="Bengaluru, Karnataka")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["success"] is True and d["location"] == "Bengaluru, Karnataka"
    assert d["soil_type"].lower() in ("alluvial", "arid", "black", "laterite", "mountain", "red", "yellow")
    assert len(d["soil_alternatives"]) == 2
    confs = [c["confidence"] for c in d["crops"]]
    assert len(confs) == 3 and confs == sorted(confs, reverse=True)
    for c in d["crops"]:
        assert c["yield"] is None and "explanation" in c and c["explanation"]["factors"]
    assert d["feature_order"][-1] == "soil_type_encoded"
    assert d["feature_vector"][-1] == d["soil_type_encoded"]
    assert d["npk_source_type"] == "published_measured" and d["npk_unit"].startswith("kg/ha")
    assert d["rainfall"] == 95.0 and "30 days" in d["rainfall_definition"]
    assert d["ph_source"] == "test-soilgrids" and d["ph_is_fallback"] is False
    assert "not the chance of a successful harvest" in d["disclaimer"]
    assert d["recommendation_status"] in ("supported", "caution", "qualified")
    kinds = {f["feature"]: f["source_kind"] for f in d["input_assessment"]["features"]}
    assert kinds["N"] == "published_measured" and kinds["ph"] == "modelled_estimate"
    assert kinds["rainfall"] == "aggregated_observation"
    # Saved to history with OOD/source fields
    hist = client.get("/history").json()["history"]
    assert len(hist) == 1 and hist[0]["npk_source_type"] == "published_measured"


def test_prediction_is_not_returned_when_history_persistence_fails(
    client, mock_env, accepted_soil_image, monkeypatch
):
    from backend import main

    def fail_save(*_args, **_kwargs):
        raise OSError("database unavailable")

    monkeypatch.setattr(main.history, "save_prediction", fail_save)

    response = _post(client, accepted_soil_image[0])

    assert response.status_code == 503
    assert response.json()["code"] == "history_unavailable"
    assert "could not be saved to history" in response.json()["message"]


def test_unknown_location_requires_soil_test(client, mock_env, tmp_history, accepted_soil_image):
    r = _post(client, accepted_soil_image[0], lat=DELHI[0], lon=DELHI[1])
    assert r.status_code == 422
    body = r.json()
    assert body["code"] == "missing_inputs" and "N/P/K" in body["detail"]["missing"]


def test_unknown_location_with_soil_test_values(client, mock_env, tmp_history, accepted_soil_image):
    r = _post(client, accepted_soil_image[0], lat=DELHI[0], lon=DELHI[1], soil_n=90, soil_p=40, soil_k=45, soil_ph=7.1)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["npk_source_type"] == "user_soil_test" and d["N"] == 90
    assert d["ph"] == 7.1 and d["ph_is_user_supplied"] is True


def test_weather_failure_refuses_prediction(client, mock_env, tmp_history, accepted_soil_image):
    mock_env["weather"].update(temperature=None, humidity=None, rainfall=None, errors=["Open-Meteo: request timed out"])
    r = _post(client, accepted_soil_image[0])
    assert r.status_code == 422
    missing = r.json()["detail"]["missing"]
    assert "temperature/humidity" in missing and "rainfall" in missing


def test_soilgrids_failure_needs_ph(client, mock_env, tmp_history, accepted_soil_image):
    mock_env["soil"].update(ph=None, error="SoilGrids unavailable: request timed out")
    r = _post(client, accepted_soil_image[0])
    assert r.status_code == 422 and "ph" in r.json()["detail"]["missing"]
    r2 = _post(client, accepted_soil_image[0], soil_ph=6.2)
    assert r2.status_code == 200 and r2.json()["ph"] == 6.2


def test_ood_inputs_are_flagged(client, mock_env, tmp_history, accepted_soil_image):
    r = _post(client, accepted_soil_image[0], soil_n=400, soil_p=40, soil_k=45)
    d = r.json()
    assert d["npk_out_of_training_range"] is True and "N" in d["npk_ood_features"]
    assert d["N"] == 400                                    # not clipped
    assert any("outside the range" in w for w in d["warnings"])


def test_missing_model_returns_503(client, mock_env, tmp_history, accepted_soil_image, monkeypatch):
    from backend import predict_api
    monkeypatch.setattr(predict_api, "_ml_model", None)
    monkeypatch.setattr(predict_api, "ML_MODEL_PATH", "Z:/definitely/missing/crop_model.pkl")
    r = _post(client, accepted_soil_image[0])
    assert r.status_code == 503 and r.json()["code"] == "model_unavailable"


# ── History endpoints ─────────────────────────────────────────────────────────
def test_history_endpoints(client, mock_env, tmp_history, accepted_soil_image):
    _post(client, accepted_soil_image[0])
    items = client.get("/history?sort=crop").json()["history"]
    assert len(items) == 1
    pid = items[0]["id"]
    assert client.get(f"/history/{pid}").json()["id"] == pid
    assert client.get("/history/stats").json()["total_predictions"] == 1
    assert client.get("/history?sort=bogus").status_code == 422
    assert client.delete("/history").status_code == 400            # needs confirm=true
    assert client.delete(f"/history/{pid}").json()["success"] is True
    assert client.get(f"/history/{pid}").status_code == 404
    _post(client, accepted_soil_image[0])
    assert client.delete("/history?confirm=true").json()["deleted"] == 1


def test_production_history_requires_admin_session(client, monkeypatch):
    from backend import main

    monkeypatch.setattr(main, "ENVIRONMENT", "production")
    monkeypatch.setattr(main, "ADMIN_PASSWORD", "a-strong-admin-password")
    monkeypatch.setattr(main, "SESSION_SECRET", "s" * 48)
    with TestClient(main.app, base_url="https://testserver") as secure_client:
        origin = "http://localhost:3000"
        assert secure_client.get("/auth/session").json() == {"required": True, "authenticated": False}
        assert secure_client.get("/history").status_code == 401
        assert secure_client.get("/history/stats").status_code == 401
        assert secure_client.get("/history/soil-types").status_code == 401
        assert secure_client.get("/history/not-a-record").status_code == 401
        assert secure_client.delete("/history/not-a-record").status_code == 401
        assert secure_client.delete("/history?confirm=true").status_code == 401

        invalid = secure_client.post("/auth/login", json={"password": "wrong"}, headers={"Origin": origin})
        assert invalid.status_code == 401
        login = secure_client.post(
            "/auth/login", json={"password": "a-strong-admin-password"}, headers={"Origin": origin}
        )
        assert login.status_code == 200 and login.json()["authenticated"] is True
        assert login.headers["access-control-allow-origin"] == origin
        assert login.headers["access-control-allow-credentials"] == "true"
        cookie = login.headers["set-cookie"].lower()
        assert "httponly" in cookie and "secure" in cookie and "samesite=none" in cookie
        assert secure_client.get("/auth/session").json()["authenticated"] is True
        assert secure_client.get("/history", headers={"Origin": origin}).status_code == 200
        assert secure_client.get("/history/stats").status_code == 200
        assert secure_client.delete("/history?confirm=true").status_code == 200

        assert secure_client.post("/auth/logout").status_code == 200
        assert secure_client.get("/history").status_code == 401


def test_production_requires_configured_admin_secrets(monkeypatch):
    from backend import main

    monkeypatch.setattr(main, "ENVIRONMENT", "production")
    monkeypatch.setattr(main, "ADMIN_PASSWORD", "")
    monkeypatch.setattr(main, "SESSION_SECRET", "")
    with pytest.raises(RuntimeError, match="CROPSENSE_ADMIN_PASSWORD"):
        with TestClient(main.app):
            pass


def test_admin_login_is_rate_limited(client, monkeypatch):
    from backend import main

    monkeypatch.setattr(main, "ENVIRONMENT", "development")
    monkeypatch.setattr(main, "ADMIN_PASSWORD", "a-strong-admin-password")
    monkeypatch.setattr(main, "SESSION_SECRET", "s" * 48)
    monkeypatch.setattr(main, "RATE_LIMITS", {"/auth/login": 2})
    responses = [client.post("/auth/login", json={"password": "wrong"}) for _ in range(3)]
    assert [response.status_code for response in responses] == [401, 401, 429]


def test_blocked_when_inputs_far_outside_training(client, mock_env, tmp_history, accepted_soil_image):
    r = _post(client, accepted_soil_image[0], soil_n=370, soil_p=40, soil_k=45)
    d = r.json()
    assert r.status_code == 200
    assert d["recommendation_status"] == "blocked"
    assert d["crops"] == [] and len(d["unvalidated_crops"]) == 3      # ranking withheld, kept separately
    assert "N" in d["input_assessment"]["extreme"]
    hist = client.get("/history").json()["history"][0]
    assert hist["recommendation_status"] == "blocked" and hist["crops_withheld"] is True


def test_rate_limit(client, mock_env, tmp_history, monkeypatch):
    from backend import main
    monkeypatch.setattr(main, "RATE_LIMITS", {"/predict": 2, "/chat": 0})
    codes = [_post(client, b"not an image", ctype="image/gif").status_code for _ in range(3)]
    assert codes[:2] == [415, 415] and codes[2] == 429
    r = _post(client, b"x", ctype="image/gif")
    assert r.json()["code"] == "rate_limited" and int(r.headers["retry-after"]) > 0


def test_security_headers(client):
    h = client.get("/health").headers
    assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "DENY"


def test_health_reports_history_store(client, tmp_history):
    assert client.get("/health").json()["history_store"]["ok"] is True


def test_chat_failure_does_not_affect_prediction(client, mock_env, tmp_history, accepted_soil_image, monkeypatch):
    """A broken chatbot provider must not break the crop recommendation workflow."""
    from backend.rag import pipeline

    async def boom(*a, **k):
        raise RuntimeError("provider down")
    monkeypatch.setattr(pipeline, "answer", boom)
    from backend.main import app
    with TestClient(app, raise_server_exceptions=False) as real:     # behave like the real server
        r = real.post("/chat", json={"message": "hello"})
        assert r.status_code == 500 and r.json()["code"] == "internal_error"
        assert "provider down" not in r.text                         # internals not leaked
        assert _post(real, accepted_soil_image[0]).status_code == 200
