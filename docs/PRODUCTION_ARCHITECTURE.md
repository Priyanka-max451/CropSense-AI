# Production Architecture

## 1. Components

```
 Browser (React SPA, static files on nginx / a CDN)
   │  HTTPS, JSON + multipart
   ▼
 Reverse proxy / platform load balancer (TLS)
   │
   ▼
 FastAPI backend container (one uvicorn worker per container)
   ├─ API layer           backend/main.py         validation, error format, CORS, rate limit, security headers, /health
   ├─ Orchestration       backend/predict_api.py  pipeline below; no business logic in routes
   ├─ ML inference        cnn/predict_soil.py     MobileNetV2 (TensorFlow), max N concurrent (semaphore)
   │                      models/crop_model.pkl   Random Forest (scikit-learn), loaded once at startup
   ├─ Compatibility       backend/input_assessment.py   per-input source, training range, severity → status
   ├─ Explanations        backend/crop_profiles.py      per-crop training ranges, soil-fit table
   ├─ Reference data      backend/npk_lookup.py         Karnataka NPK table (read once), ≤ 75 km
   ├─ External services   backend/environment.py        OpenWeatherMap, Open-Meteo, SoilGrids (timeouts, no fake fallbacks)
   ├─ Persistence         backend/history.py            SQLite (WAL) on a persistent volume
   └─ Chatbot             backend/chat.py, backend/rag/, backend/soilgrids/   FAISS + embeddings (+ optional LLM)
```

There are no circular imports. Dependencies flow `main → predict_api → {cnn, npk_lookup, environment, input_assessment, crop_profiles, utils}`, and `main → history`. Each module can be tested on its own (see `tests/test_core.py`).

## 2. Request workflow: `POST /predict` (verified against the code)

```
1. Upload checks (main.py)          content-type ∈ {jpeg, png}, ≤ MAX_UPLOAD_MB, magic bytes, coordinates in range
2. Soil classification              decode → quality/domain checks → MobileNetV2 → top class + 2 alternatives
                                    (worker thread; ≤ MAX_CONCURRENT_INFERENCES at once)
3. Environmental data (parallel)    weather: OpenWeatherMap → Open-Meteo; rainfall: past 30 days (Open-Meteo)
                                    soil pH: SoilGrids 0–5 cm (cached per ~100 m cell) — skipped if the user gave pH
4. NPK                              user soil test, or the nearest Karnataka reference ≤ 75 km (measured / proxy)
5. Completeness                     any missing input → 422 missing_inputs (nothing invented)
6. Compatibility layer              per-input source + training range → supported / caution / qualified / blocked
7. Random Forest                    8 features in fixed order → probabilities → top 3 (fruit crops optional)
8. Explanations                     each input vs the crop's training range; soil fit; weather fit
9. Response                         blocked → crops = [] and unvalidated_crops = ranking (clearly labelled)
10. History                         saved to SQLite (a failure is logged and never breaks the response)
```

End-to-end latency observed in browser tests was 4.7–56.7 s, dominated by the external weather and soil APIs. Measured on the development laptop (CPU only):

- CNN inference, including the quality checks: median 0.9 s, max 1.3 s
- Cold start (TensorFlow import plus model load): about 68 s, so `/health` reports the models as loading until then. The Docker health check allows 120 s for startup.

## 3. API contract

- **Success:** `PredictionResponse`. The required keys are `success`, `location`, `soil_type`, `soil_confidence`, `crops`, `warnings` and `disclaimer`, plus documented extras: `input_assessment`, `recommendation_status`, `unvalidated_crops`, sources, timestamps and rainfall definitions.
- **Errors:** always `{"success": false, "code": "...", "message": "...", "detail": ...}`.

  | HTTP | Codes |
  |---|---|
  | 400 | `invalid_image`, `non_soil_image`, `low_confidence` |
  | 413 | `file_too_large` |
  | 415 | `unsupported_format` |
  | 422 | `invalid_request`, `missing_inputs` |
  | 429 | `rate_limited` (with `Retry-After`) |
  | 500 | `internal_error` (no internals in production) |
  | 503 | `model_unavailable` |

- **Health:** `GET /health` reports the crop model, soil model, history store, external-service configuration (booleans only), limits and environment.

## 4. Data and artefacts

| Artefact | Size | In git? | Notes |
|---|---|---|---|
| `models/soil_cnn_model.keras` | ~14 MB | Yes | Under GitHub's 100 MB limit; versioned with its metrics and class file |
| `models/crop_model.pkl` | ~13 MB | Yes | Random Forest |
| `models/soil_classes.json`, `*_metrics.json` | < 1 MB | Yes | Must ship with the model |
| `cnn/dataset/` (train/val/test) | ~103 MB | Optional | Not needed at runtime; excluded from the image. Consider Git LFS or re-creating it with `prepare_genuine_dataset.py` (licence: CC BY-NC) |
| `backend/rag/index/` | small | No | Built in the Docker image at build time |
| `data/cropsense.db` | grows | **No** | Runtime data with user locations; persistent volume |

The model files are small enough for git. For model updates, keep each model together with its `metrics.json` and `soil_classes.json` in the same commit, and tag releases so a rollback restores a consistent set.

## 5. Security
- **CORS:** explicit origins only; `*` is refused. No credentials.
- **Uploads:** size cap; type checked on both declared type and magic bytes; decoded in memory and never written to disk. Filenames are stored only as base names.
- **Rate limits:** per IP on prediction and chat. In-memory, so they apply per process; use a shared store or the platform's limits when running more than one instance.
- **Headers:** `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Cache-Control: no-store` on API responses.
- **Secrets:** environment variables only. Keys are never logged, and `/health` exposes only booleans.
- **Container:** runs as a non-root user; production disables `/docs` and hides internal error details.
- **Dependencies:** minimum versions include current security fixes; the Docker build runs `pip-audit` and fails on known vulnerabilities.
- **Not implemented:** user accounts and authentication. History is shared by everyone using a deployment, so don't expose a public deployment with real farmer data without adding authentication.

## 6. Scaling notes
- Memory: about 2–3 GB per backend process (TensorFlow, plus PyTorch for the chatbot embeddings). Scale out with containers, not more uvicorn workers.
- SQLite with WAL handles one container well. For more than one backend instance, move history to PostgreSQL. The `history.py` interface is small, at about 8 functions.
- Weather is never cached, so it stays fresh. SoilGrids results are cached per ~100 m cell, because they are a static model product.
