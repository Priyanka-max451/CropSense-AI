"""
main.py — FastAPI entrypoint for CropSense AI.

Run (from project root):  uvicorn backend.main:app --reload
Interactive API docs:     http://127.0.0.1:8000/docs

Error responses always have the shape
    {"success": false, "code": "<machine_code>", "message": "<human text>", "detail": ...}
"""
import asyncio
import hashlib
import hmac
import logging
import os
import secrets
import sys
import threading
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from typing import List, Optional

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT_DIR)
# Ensure KERAS_HOME is set before importing TensorFlow to avoid PermissionError
# on ~/.keras/keras.json in sandboxed / CI / restricted environments.
os.environ.setdefault("KERAS_HOME", os.path.join(ROOT_DIR, ".cache", "keras"))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"),
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("cropsense.api")

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile  # noqa: E402
from fastapi.exceptions import RequestValidationError  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402
from pydantic import BaseModel, ConfigDict, Field  # noqa: E402

from backend import environment, history  # noqa: E402
from backend.predict_api import MissingInputs, crop_model_status, predict_crop, _load_ml_model  # noqa: E402
from cnn.predict_soil import InvalidSoilImage, SoilProcessingError, soil_model_status, _load as _load_soil  # noqa: E402
from backend.chat import router as chat_router  # noqa: E402

MAX_UPLOAD_MB = float(os.getenv("MAX_UPLOAD_MB", "8"))
MAX_UPLOAD_BYTES = int(MAX_UPLOAD_MB * 1024 * 1024)
ALLOWED_TYPES = {"image/jpeg", "image/jpg", "image/png"}
CORS_ORIGINS = [o.strip() for o in os.getenv(
    "CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",") if o.strip()]
if "*" in CORS_ORIGINS:
    raise RuntimeError("CORS_ORIGINS must list explicit origins; '*' is not allowed.")
ENVIRONMENT = os.getenv("ENVIRONMENT", "development").lower()
ENABLE_DOCS = os.getenv("ENABLE_DOCS", "false" if ENVIRONMENT == "production" else "true").lower() == "true"
TRUST_PROXY = os.getenv("TRUST_PROXY", "false").lower() == "true"     # honour X-Forwarded-For (behind a proxy only)
RATE_LIMITS = {                                                        # requests per client per minute; 0 = off
    "/predict": int(os.getenv("RATE_LIMIT_PREDICT_PER_MIN", "10")),
    "/chat": int(os.getenv("RATE_LIMIT_CHAT_PER_MIN", "30")),
    "/auth/login": int(os.getenv("RATE_LIMIT_LOGIN_PER_MIN", "5")),
}
ADMIN_PASSWORD = os.getenv("CROPSENSE_ADMIN_PASSWORD", "")
SESSION_SECRET = os.getenv("CROPSENSE_SESSION_SECRET", "")
SESSION_COOKIE = "cropsense_session"
SESSION_TTL_SECONDS = 12 * 60 * 60


@asynccontextmanager
async def lifespan(_app: FastAPI):
    _validate_auth_config()
    # Load both models in the background so the first request is fast and failures show in /health.
    async def _warm():
        for name, fn in (("crop model", _load_ml_model), ("soil CNN", _load_soil)):
            try:
                await asyncio.to_thread(fn)
                log.info("%s loaded", name)
            except Exception as e:
                log.error("%s failed to load: %s", name, e)
    task = asyncio.create_task(_warm())
    yield
    task.cancel()


def _validate_auth_config():
    if ENVIRONMENT != "development" or ADMIN_PASSWORD or SESSION_SECRET:
        if len(ADMIN_PASSWORD) < 16:
            raise RuntimeError("CROPSENSE_ADMIN_PASSWORD must contain at least 16 characters outside development.")
        if len(SESSION_SECRET) < 32:
            raise RuntimeError("CROPSENSE_SESSION_SECRET must contain at least 32 characters outside development.")


def _session_signature(payload: str) -> str:
    key = hmac.new(SESSION_SECRET.encode(), ADMIN_PASSWORD.encode(), hashlib.sha256).digest()
    return hmac.new(key, payload.encode(), hashlib.sha256).hexdigest()


def _valid_session(request: Request) -> bool:
    token = request.cookies.get(SESSION_COOKIE, "")
    try:
        issued_at, nonce, signature = token.split(".", 2)
        issued = int(issued_at)
    except (ValueError, TypeError):
        return False
    now = int(time.time())
    if issued > now or now - issued > SESSION_TTL_SECONDS:
        return False
    payload = f"{issued_at}.{nonce}"
    return hmac.compare_digest(signature, _session_signature(payload))


def _require_history_auth(request: Request):
    if ENVIRONMENT != "development" and not _valid_session(request):
        raise HTTPException(
            status_code=401,
            detail={"code": "authentication_required", "message": "Sign in to access prediction history."},
        )


app = FastAPI(
    title="CropSense AI",
    version="3.1.0",
    description="Soil photo + location → soil type, environmental inputs and top-3 crop recommendations. "
                "Decision support only; see /docs for request examples.",
    lifespan=lifespan,
    docs_url="/docs" if ENABLE_DOCS else None,
    redoc_url="/redoc" if ENABLE_DOCS else None,
    openapi_url="/openapi.json" if ENABLE_DOCS else None,
)


# ── Rate limiting (in-memory sliding window, per client IP) ───────────────────
# Suitable for a single server process. For several instances use a shared store
# (e.g. Redis) or the hosting platform's rate limiting — see docs/DEPLOYMENT_GUIDE.md.
_hits = defaultdict(deque)
_hits_lock = threading.Lock()


def _client_ip(request: Request) -> str:
    if TRUST_PROXY:
        fwd = request.headers.get("x-forwarded-for")
        if fwd:
            return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


@app.middleware("http")
async def _rate_limit_and_headers(request: Request, call_next):
    if request.method == "POST":
        bucket = next((b for b in RATE_LIMITS if request.url.path.startswith(b)), None)
        limit = RATE_LIMITS.get(bucket, 0) if bucket else 0
        if limit > 0:
            key, now = (bucket, _client_ip(request)), time.monotonic()
            with _hits_lock:
                q = _hits[key]
                while q and now - q[0] > 60:
                    q.popleft()
                if len(q) >= limit:
                    retry = int(60 - (now - q[0])) + 1
                    resp = _error(429, "rate_limited",
                                  f"Too many requests. Please wait {retry} seconds and try again.")
                    resp.headers["Retry-After"] = str(retry)
                    return resp
                q.append(now)
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Cache-Control", "no-store")
    return response

app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_credentials=True,
                   allow_methods=["GET", "POST", "DELETE"], allow_headers=["*"])
app.include_router(chat_router)   # Krishi Mitra chatbot: /chat, /chat/location, /chat/tts, ...


# ── Error handling ────────────────────────────────────────────────────────────
class ErrorResponse(BaseModel):
    success: bool = False
    code: str
    message: str
    detail: Optional[object] = None


def _error(status: int, code: str, message: str, detail=None) -> JSONResponse:
    return JSONResponse(status_code=status, content={"success": False, "code": code, "message": message,
                                                     "detail": detail if detail is not None else message})


@app.exception_handler(HTTPException)
async def _http_exc(_req: Request, exc: HTTPException):
    if isinstance(exc.detail, dict) and "code" in exc.detail:
        return _error(exc.status_code, exc.detail["code"], exc.detail.get("message", ""), exc.detail)
    return _error(exc.status_code, "http_error", str(exc.detail))


@app.exception_handler(RequestValidationError)
async def _validation_exc(_req: Request, exc: RequestValidationError):
    fields = [".".join(str(x) for x in e["loc"][1:]) + ": " + e["msg"] for e in exc.errors()]
    return _error(422, "invalid_request", "Invalid request: " + "; ".join(fields), fields)


@app.exception_handler(Exception)
async def _unhandled(_req: Request, exc: Exception):
    log.exception("Unhandled error")
    return _error(500, "internal_error", "Unexpected server error. Check the backend log.")


# ── Health ────────────────────────────────────────────────────────────────────
class HealthResponse(BaseModel):
    status: str
    environment: str
    crop_model: dict
    soil_model: dict
    history_store: dict
    external_services: dict
    max_upload_mb: float
    rate_limits_per_min: dict


@app.get("/")
def root():
    return {"status": "ok", "message": "CropSense AI API is running. POST an image to /predict; see /docs."}


@app.get("/health", response_model=HealthResponse)
def health(response: Response):
    """Model availability and service configuration (never returns secret values)."""
    crop, soil, store = crop_model_status(), soil_model_status(), history.health()
    ok = crop["loaded"] and soil["loaded"] and store["ok"] and not crop["error"] and not soil["error"]
    response.status_code = 200 if ok else 503
    return {"status": "ok" if ok else "degraded", "environment": ENVIRONMENT, "crop_model": crop,
            "soil_model": soil, "history_store": store, "external_services": environment.config_status(),
            "max_upload_mb": MAX_UPLOAD_MB, "rate_limits_per_min": RATE_LIMITS}


# ── Prediction ────────────────────────────────────────────────────────────────
class PredictionResponse(BaseModel):
    model_config = ConfigDict(extra="allow")
    success: bool
    location: str
    soil_type: str
    soil_confidence: float
    crops: List[dict]
    warnings: List[str]
    disclaimer: str


class AdminLoginRequest(BaseModel):
    password: str = Field(min_length=1, max_length=256)


_MAGIC = {b"\xff\xd8\xff": "image/jpeg", b"\x89PNG\r\n\x1a\n": "image/png"}


def _sniff(data: bytes) -> Optional[str]:
    return next((t for sig, t in _MAGIC.items() if data.startswith(sig)), None)


@app.post("/predict", response_model=PredictionResponse,
          responses={400: {"model": ErrorResponse}, 413: {"model": ErrorResponse},
                     415: {"model": ErrorResponse}, 422: {"model": ErrorResponse}, 503: {"model": ErrorResponse}})
async def predict(
    image: UploadFile = File(..., description="Soil photo (JPG/JPEG/PNG, max MAX_UPLOAD_MB)"),
    latitude: float = Form(..., ge=-90, le=90, description="Latitude in decimal degrees"),
    longitude: float = Form(..., ge=-180, le=180, description="Longitude in decimal degrees"),
    include_fruits: bool = Form(False, description="Include fruit and tree crops"),
    location_name: Optional[str] = Form(None, max_length=300, description="Readable place name shown to the user"),
    soil_n: Optional[float] = Form(None, ge=0, le=2000, description="Soil test N (kg/ha), optional"),
    soil_p: Optional[float] = Form(None, ge=0, le=1000, description="Soil test P (kg/ha), optional"),
    soil_k: Optional[float] = Form(None, ge=0, le=3000, description="Soil test K (kg/ha), optional"),
    soil_ph: Optional[float] = Form(None, ge=3, le=11, description="Soil test pH, optional"),
):
    """Soil photo + coordinates → soil type, inputs with sources, top-3 crops with explanations."""
    if image.content_type not in ALLOWED_TYPES:
        return _error(415, "unsupported_format",
                      f"Unsupported file type '{image.content_type}'. Please upload a JPG or PNG photo.")
    data = await image.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        return _error(413, "file_too_large", f"Image is larger than {MAX_UPLOAD_MB:g} MB. Please upload a smaller photo.")
    if not data:
        return _error(400, "empty_file", "The uploaded file is empty.")
    if _sniff(data) is None:
        return _error(415, "unsupported_format", "The file content is not a JPG or PNG image.")

    overrides = {"N": soil_n, "P": soil_p, "K": soil_k, "ph": soil_ph}
    try:
        result = await predict_crop(data, latitude, longitude, include_fruits=include_fruits, overrides=overrides)
    except InvalidSoilImage as e:
        msg = str(e)
        code = "low_confidence" if "uncertain" in msg.lower() else "invalid_image" if "could not be read" in msg.lower() \
            else "non_soil_image"
        return _error(400, code, msg)
    except MissingInputs as e:
        return _error(422, "missing_inputs", str(e), {"missing": e.missing})
    except FileNotFoundError as e:
        log.error("Model unavailable: %s", e)
        return _error(503, "model_unavailable", "A prediction model is not available on the server. "
                      "Ask the administrator to check /health.",
                      None if ENVIRONMENT == "production" else str(e))
    except SoilProcessingError as e:
        log.error("Soil processing error: %s", e)
        return _error(500, "prediction_failed", "The soil image could not be processed. Please try another photo.")

    if location_name:
        result["location"] = location_name.strip()
    try:
        await asyncio.to_thread(history.save_prediction, result, image.filename)
    except Exception:
        log.exception("Failed to save prediction to persistent history")
        return _error(
            503,
            "history_unavailable",
            "The prediction could not be saved to history. Please retry later.",
        )
    return result


# ── History ───────────────────────────────────────────────────────────────────
@app.post("/auth/login")
def admin_login(payload: AdminLoginRequest, response: Response):
    if not ADMIN_PASSWORD or not SESSION_SECRET:
        raise HTTPException(
            status_code=503,
            detail={"code": "authentication_not_configured", "message": "Admin login is not configured."},
        )
    _validate_auth_config()
    if not hmac.compare_digest(payload.password.encode(), ADMIN_PASSWORD.encode()):
        raise HTTPException(
            status_code=401,
            detail={"code": "invalid_credentials", "message": "The password is incorrect."},
        )
    issued_at = str(int(time.time()))
    session_payload = f"{issued_at}.{secrets.token_urlsafe(16)}"
    token = f"{session_payload}.{_session_signature(session_payload)}"
    secure_cookie = ENVIRONMENT != "development"
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        secure=secure_cookie,
        samesite="none" if secure_cookie else "lax",
        path="/",
    )
    return {"authenticated": True}


@app.post("/auth/logout")
def admin_logout(response: Response):
    secure_cookie = ENVIRONMENT != "development"
    response.delete_cookie(
        SESSION_COOKIE,
        httponly=True,
        secure=secure_cookie,
        samesite="none" if secure_cookie else "lax",
        path="/",
    )
    return {"authenticated": False}


@app.get("/auth/session")
def admin_session(request: Request):
    required = ENVIRONMENT != "development"
    return {"required": required, "authenticated": _valid_session(request) if required else False}


@app.get("/history", dependencies=[Depends(_require_history_auth)])
def get_prediction_history(limit: int = Query(50, ge=1, le=1000), soil_type: Optional[str] = None,
                           search: Optional[str] = Query(None, max_length=200), crop: Optional[str] = None,
                           sort: str = Query("date_desc", pattern="^(date_desc|date_asc|crop)$")):
    return {"history": history.get_history(limit=limit, soil_type_filter=soil_type, search=search,
                                           crop=crop, sort=sort)}


@app.get("/history/stats", dependencies=[Depends(_require_history_auth)])
def get_history_stats():
    return history.get_stats()


@app.get("/history/soil-types", dependencies=[Depends(_require_history_auth)])
def get_soil_types_endpoint():
    return {"soil_types": history.get_soil_types()}


@app.get("/history/{prediction_id}", dependencies=[Depends(_require_history_auth)])
def get_prediction(prediction_id: str):
    p = history.get_prediction_by_id(prediction_id)
    if not p:
        raise HTTPException(status_code=404, detail="Prediction not found")
    return p


@app.delete("/history/{prediction_id}", dependencies=[Depends(_require_history_auth)])
def delete_prediction_endpoint(prediction_id: str):
    if history.delete_prediction(prediction_id):
        return {"success": True, "message": "Prediction deleted successfully"}
    raise HTTPException(status_code=404, detail="Prediction not found")


@app.delete("/history", dependencies=[Depends(_require_history_auth)])
def clear_history_endpoint(confirm: bool = Query(False, description="Must be true to clear all history")):
    if not confirm:
        raise HTTPException(status_code=400, detail="Pass confirm=true to delete all prediction history.")
    return {"success": True, "deleted": history.clear_history()}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend.main:app", host="127.0.0.1", port=8000, reload=ENVIRONMENT != "production")
