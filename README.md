# CropSense AI

**CropSense AI** is a web application that recommends crops from a photo of your soil and your location. A deep-learning model identifies the soil type from the photo. The app then combines it with live weather, satellite-derived soil pH and regional soil-nutrient data, and a Random Forest ranks the most suitable crops. Every input is shown with its source, and anything uncertain is flagged.

> **Decision support only.** Model confidence is not a guarantee of harvest. Confirm recommendations with a laboratory soil test and your local agriculture officer / Krishi Vigyan Kendra.

---

## Problem statement

Small farmers often choose crops by habit, without soil-test results or a combined view of soil and climate. Soil testing is slow, and the data that does exist (weather services, soil maps, published district surveys) is scattered across sources. CropSense AI brings these together in one guided workflow: photo, then location, then explained crop options. It is honest about where each number comes from and how reliable it is.

## Main features

| Feature | Details |
|---|---|
| Soil classification from a photo | MobileNetV2 transfer learning over **7 Indian soil types** (alluvial, arid, black, laterite, mountain, red, yellow), trained on 1,099 de-duplicated real photos. Shows the top alternatives, warns when confidence is low, and rejects blurry, dark or non-soil images. |
| Location | Browser GPS or place-name search (OpenStreetMap Nominatim); shows the place name and coordinates. |
| Live weather | Temperature and humidity from OpenWeatherMap (optional key) or Open-Meteo (no key). Three rainfall figures, never mixed: **past 30 days** (model input), last hour (current, with an OpenWeatherMap key) and next 7 days (forecast, display only). Retrieval time is shown. |
| Soil pH | ISRIC SoilGrids 2.0, 0–5 cm modelled estimate, labelled as such. |
| N, P, K | Nearest Karnataka reference profile (published measurement or **labelled** regional proxy, with distance). Outside coverage the user is asked for soil-test values, never given silent defaults. |
| Your own soil test | Optional N, P, K and pH from a Soil Health Card or lab report replace the estimates and are labelled as yours. |
| Crop recommendation | Production Random Forest gives the top-3 crops, with model probability (and the raw probability), soil fit, weather fit and a per-feature explanation against the crop's training range. |
| Honest metadata | Season and water need (general guidance), **Government MSP** with season and source where one exists; yield shown as "Not available" because no verified source exists. |
| Input compatibility layer | Every input is shown with its source (your soil test, published measurement, regional proxy, modelled estimate, live or aggregated weather) and its training range. Results are graded **supported / caution / qualified / blocked**. When inputs are far outside the training data, the ranking is **withheld**, and the raw model output is shown only on request, labelled "Unvalidated". Nothing is clipped or converted. |
| Crop comparison | Side-by-side table (soil suitability, inputs in range, water, season, MSP, advantages, limitations) and a confidence chart. |
| History | SQLite database (survives restarts; the old JSON history is migrated automatically). Search, filter by soil or crop, sort, details, delete and clear-all. |
| PDF report | Printable A4 report: location, soil, NPK, weather, pH, top-3 and comparison, warnings, data sources, disclaimer. |
| Krishi Mitra chatbot | SoilGrids-aware RAG assistant (Gemini, Claude or offline mode), in 11 Indian languages with voice. See [docs/CHATBOT_RAG.md](docs/CHATBOT_RAG.md). |
| 11 languages | English, Hindi, Kannada, Telugu, Tamil, Malayalam, Marathi, Bengali, Gujarati, Punjabi, Odia. |

## Technology stack

- **Backend:** Python 3.10+, FastAPI, Pydantic v2, httpx, TensorFlow/Keras (MobileNetV2), scikit-learn **1.9.1** (Random Forest), XGBoost (comparison only), pandas
- **Chatbot:** sentence-transformers (multilingual-e5-small), FAISS, LangChain, Google Gemini / Anthropic Claude (optional), gTTS
- **Frontend:** React 18, Vite 6, Vitest 4, framer-motion, lucide-react, axios
- **External data:** Open-Meteo, OpenWeatherMap (optional), ISRIC SoilGrids 2.0, OpenStreetMap Nominatim
- **Testing:** pytest 9.x, pytest-asyncio 1.x, Vitest 4, Playwright (end-to-end, using installed Chrome)

## Architecture

```
┌──────────── React frontend (localhost:3000) ────────────┐
│ Landing → Location + photo (+ optional soil test)       │
│ → Results → Compare → History → PDF report · Chatbot    │
└──────────────────────────┬──────────────────────────────┘
                           │ POST /predict (multipart)
┌──────────────────────────▼──────────────────────────────┐
│ FastAPI backend (localhost:8000)                        │
│  1. Upload checks: type, size, magic bytes              │
│  2. Soil CNN (MobileNetV2, 7 classes)  [worker thread]  │
│  3. In parallel:                                        │
│       Weather: OpenWeatherMap → Open-Meteo              │
│       30-day rainfall: Open-Meteo                       │
│       Soil pH: ISRIC SoilGrids (0–5 cm)                 │
│  4. N, P, K: nearest Karnataka reference (≤ 75 km)      │
│       or the user's soil test                           │
│  5. Missing input? → 422 missing_inputs                 │
│       (no invented values)                              │
│  6. Compatibility layer → status                        │
│     (supported/caution/qualified/blocked)               │
│     → Random Forest (8 features) → top 3                │
│  7. Per-crop explanation (training ranges, soil fit)    │
│  8. Save to history                                     │
│                                                         │
│  Also: /health · /history* · /chat* (RAG + SoilGrids)   │
└─────────────────────────────────────────────────────────┘
```

Feature vector, in this exact order for training and inference: `[N, P, K, temperature, humidity, ph, rainfall, soil_type_encoded]`, with soil encoded alluvial=0, arid=1, black=2, laterite=3, mountain=4, red=5, yellow=6.

## Datasets and sources

| Data | Source | Notes |
|---|---|---|
| Soil photos | [Phantom-fs/Soil-Classification-Dataset](https://github.com/Phantom-fs/Soil-Classification-Dataset), original photos | **CC BY-NC 4.0** (non-commercial; see licence section). 1,189 photos; 1,099 after removing duplicates. [docs/SOIL_DATASET.md](docs/SOIL_DATASET.md) |
| Crop training data | `datasets/Crop_recommendation.csv` (public benchmark, 23 crops × 50 rows) | Soil column **assigned** from Indian soil–crop associations (`backend/create_clean_dataset.py`) |
| NPK reference | `data/karnataka_main_places_npk_project_ready_v1.csv` | 6 published measurements and 24 labelled regional proxies, Karnataka only. [docs/DATASET_DOCUMENTATION.md](docs/DATASET_DOCUMENTATION.md) |
| Weather | Open-Meteo, OpenWeatherMap | Live |
| Soil pH | ISRIC SoilGrids 2.0 | Modelled 250 m estimate |
| MSP | Government of India CCEA/PIB notifications | Kharif 2024-25, Rabi 2025-26 (check for updates) |

## Model training

```powershell
python cnn\prepare_genuine_dataset.py   # download, de-duplicate (MD5 + perceptual hash), 70/15/15 split
python cnn\train_cnn.py                 # MobileNetV2, 2-phase fine-tuning, class weights (~1 h on CPU)
python backend\create_clean_dataset.py  # crop dataset with 7-class soil column
python backend\retrain_and_evaluate.py  # production Random Forest + docs/MODEL_BASELINE_RESULTS.md
python backend\train_xgboost_demo.py    # comparison model only (separate file)
python backend\compare_models.py        # RF vs XGBoost on the same split
```

## Evaluation methodology and results

All figures are on **held-out data never used for training**.

**Soil classifier:** 164 test photos, with duplicates removed before splitting.

| | Accuracy | Balanced accuracy | Macro F1 |
|---|---|---|---|
| Raw CNN | **85.4%** | 80.5% | 0.818 |
| Full pipeline (with quality checks and rejection) | 82.3% | 77.2% | n/a |

Per-class F1 ranges from 0.62 (alluvial, only 7 test photos) to 0.96 (black). Full report: [docs/SOIL_DATASET.md](docs/SOIL_DATASET.md).

**Crop model:** stratified 80/20 split, 230 test rows.

| Model | Accuracy | Macro precision | Macro recall | Macro F1 | Role |
|---|---|---|---|---|---|
| Random Forest (200 trees) | **93.48%** | 93.77% | 93.48% | 93.29% | Production |
| XGBoost (100 rounds) | 90.00% | 90.97% | 90.00% | 90.06% | Comparison only |

Confusion matrix and per-class report: [docs/MODEL_BASELINE_RESULTS.md](docs/MODEL_BASELINE_RESULTS.md).

> These numbers measure agreement with the datasets, not success in the field. Read [docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md), especially the NPK scale mismatch, before presenting results.

## API

Interactive documentation is at **http://127.0.0.1:8000/docs** while the backend runs.

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Readiness: `503` until both models and SQLite are ready; then `200` with service configuration (no secrets) |
| POST | `/predict` | `multipart/form-data`: `image` (JPG/PNG ≤ 8 MB), `latitude`, `longitude`; optional `location_name`, `include_fruits`, `soil_n`, `soil_p`, `soil_k`, `soil_ph` |
| GET | `/history` | `limit`, `soil_type`, `crop`, `search`, `sort` = `date_desc`, `date_asc` or `crop` |
| GET | `/history/{id}`, `/history/stats`, `/history/soil-types` | Details and statistics |
| DELETE | `/history/{id}` | Delete one prediction |
| DELETE | `/history?confirm=true` | Clear all history |
| POST | `/chat`, `/chat/location`, `/chat/reset`, `/chat/tts`; GET `/chat/status` | Krishi Mitra chatbot |

Example:

```powershell
curl.exe -F "image=@cnn/dataset/test/black/black_0001.jpg;type=image/jpeg" -F latitude=15.50 -F longitude=75.10 http://127.0.0.1:8000/predict
```

Errors always look like `{"success": false, "code": "...", "message": "...", "detail": ...}`. The codes are:

| HTTP status | Codes |
|---|---|
| 400 | `invalid_image`, `non_soil_image`, `low_confidence` |
| 413 | `file_too_large` |
| 415 | `unsupported_format` |
| 422 | `invalid_request`, `missing_inputs` (with `detail.missing`) |
| 503 | `model_unavailable` |

## Installation (Windows)

**Prerequisites:** Python 3.10–3.13, Node.js 18+ (22 recommended), Git. Optional: Google Chrome for the end-to-end test.

The runtime Random Forest is pinned to **scikit-learn 1.9.1** because the checked-in model is a versioned pickle. The development constraints use `pytest>=9.0.3,<10` and `pytest-asyncio>=1.4.0,<2`. Frontend versions are locked by `frontend/package-lock.json` (React 18, Vite 6.4.6, Vitest 4.1.12); run `npm ci` to install the exact lockfile.

### 1. Backend

```powershell
cd CropSense-AI
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements-dev.txt   # runtime + test tools (requirements.txt = runtime only)
python -m pip check
copy .env.example backend\.env        # then edit backend\.env (all keys optional)
uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

The first start takes about 1 minute while TensorFlow loads. Wait for http://127.0.0.1:8000/health to return HTTP 200 with `"status": "ok"`.

### 2. Frontend (second terminal)

```powershell
cd CropSense-AI\frontend
copy .env.example .env
npm ci
npm start                             # opens http://localhost:3000
```

### 3. Environment variables (`backend\.env`)

| Variable | Required | Purpose |
|---|---|---|
| `OPENWEATHER_API_KEY` | No | Current temperature and humidity; without it Open-Meteo is used |
| `GEMINI_API_KEY` / `ANTHROPIC_API_KEY` | No | Chatbot language model; without either the chatbot runs offline |
| `CORS_ORIGINS` | No | Allowed browser origins (default `http://localhost:3000,http://127.0.0.1:3000`) |
| `MAX_UPLOAD_MB` | No | Upload limit (default 8) |
| `NPK_MAX_DISTANCE_KM` | No | NPK lookup radius (default 75) |

`frontend\.env`: `VITE_API_URL=http://localhost:8000`.

Never commit `.env` files; they are in `.gitignore`.

## Tests

```powershell
python -m pytest                      # backend tests (mocked network, real models)
python -m pytest -m live              # 2 live SoilGrids tests
cd frontend; npm test; npm run build; cd ..
python tests\e2e\run_e2e.py           # 33 browser checks (backend + frontend running)
```

Results: [docs/TESTING_REPORT.md](docs/TESTING_REPORT.md).

## Screenshots

Captured by the end-to-end test (`docs/assets/screenshots/`):

| Landing | Results | Comparison |
|---|---|---|
| ![Landing](docs/assets/screenshots/01_landing.png) | ![Results](docs/assets/screenshots/03_results.png) | ![Compare](docs/assets/screenshots/05_compare.png) |

| PDF report | History | Mobile |
|---|---|---|
| ![Report](docs/assets/screenshots/04_report.png) | ![History](docs/assets/screenshots/06_history.png) | ![Mobile](docs/assets/screenshots/07_mobile_landing.png) |

## Deployment

The static frontend is deployed on Vercel. **The backend is not deployed or verified at a public health URL.** Production history access now requires a single-admin login configured with backend-only secrets. Prediction records remain in one shared administrator history; there are no separate farmer accounts or per-user history. The repository's Render Blueprint is set to the free plan for an experiment, but Render Free provides only 512 MB RAM (the backend needs at least 3 GB) and no persistent disk; model startup may fail and SQLite history is lost on restart, redeploy, or spin-down. Do not use that configuration for production. A production backend needs at least 4 GB RAM and persistent storage. See:

- [docs/DEPLOYMENT_GUIDE.md](docs/DEPLOYMENT_GUIDE.md): Render setup from GitHub, backend health verification, Vercel API URL configuration, Docker Compose, rollback
- [docs/PRODUCTION_ARCHITECTURE.md](docs/PRODUCTION_ARCHITECTURE.md)
- [docs/ENVIRONMENT_VARIABLES.md](docs/ENVIRONMENT_VARIABLES.md)
- [docs/ML_VALIDATION_REPORT.md](docs/ML_VALIDATION_REPORT.md)

```bash
cp .env.production.example backend/.env.production    # edit CORS_ORIGINS etc.
PUBLIC_API_URL=https://api.your-domain.org docker compose up -d --build
```

## Limitations

The main ones (full list: [docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md)):

1. **NPK scale mismatch.** Soil-test available-nutrient values (N ≈ 200–370 kg/ha) lie far outside the crop training data (N ≤ 154). No validated conversion exists, so none is applied. Many Karnataka results are therefore *qualified* (low reliability) or *blocked* (ranking withheld).
2. **The crop dataset's soil column is assigned** from soil–crop associations, not measured.
3. **Rainfall uses a 30-day window**, an assumption based on the training data's range.
4. **NPK covers Karnataka only**, and 24 of its 31 reference places are proxies.
5. **The soil classifier has not been validated on phone photos from the field.** Alluvial and yellow have few training photos.
6. **No yield data.** MSP is a floor price, not a market price.

## Future improvements

- A crop dataset with soil-test available nutrients and real yield outcomes; retrain on it.
- Field-collected soil photos (with GPS) for validation and fine-tuning.
- Soil Health Card integration at village level, when continuous values are published.
- Live mandi prices (Agmarknet) with dates; verified yield statistics.
- Long-term rainfall normals in addition to the 30-day window.
- Native-speaker translations for the newer interface text (coverage: 72–74%, see `docs/i18n_coverage.json`).
- Per-user accounts/history and PostgreSQL for multi-instance deployments.
- Keep the dependency audit clean; the former Create React App toolchain has been replaced with Vite after its unsupported build chain produced npm audit findings.

## Project structure

```
backend/       FastAPI app: main.py, predict_api.py, environment.py, npk_lookup.py, crop_profiles.py,
               history.py, utils.py, chat.py, rag/, soilgrids/, training scripts
cnn/           predict_soil.py, train_cnn.py, prepare_genuine_dataset.py, dataset/ (train/val/test + manifest)
datasets/      Crop recommendation data (original + soil-labelled)
data/          Karnataka NPK reference data; runtime history (git-ignored)
models/        crop_model.pkl, crop_model_xgboost_demo.pkl, soil_cnn_model.keras/.h5, soil_classes.json, metrics
frontend/      Vite + React app (src/pages, src/api.js, src/reportUtils.js, src/i18n, src/chat)
tests/         pytest suites, e2e/, results/, manual/ (legacy scripts, not automated)
docs/          Reports: audit, soil dataset, limitations, testing, final implementation, model results
research/      SHC calibration and model-behaviour studies (not used in production)
archive/       Earlier snapshots
```

## Licence and citation

The project's own code is provided for educational and research use under the MIT License.

**Landing-page photo:** ["Green Beds, farmlands India"](https://commons.wikimedia.org/wiki/File:Green_Beds,_farmlands_India.jpg) by Raj, [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/).

**Soil image dataset** (`cnn/dataset/`, and the soil CNN trained on it): the *Original Dataset* of the [Soil-Classification-Dataset](https://github.com/Phantom-fs/Soil-Classification-Dataset) by Farhan Sheth et al., licensed **CC BY-NC 4.0**. It may be used only for **non-commercial** purposes, with credit to the authors. Cite:

> F. Sheth, P. Mathur, A. K. Gupta, S. Chaurasia, "An advanced artificial intelligence framework integrating ensembled convolutional neural networks and Vision Transformers for precise soil classification with adaptive fuzzy logic-based crop recommendations," *Engineering Applications of Artificial Intelligence*, 2025. https://doi.org/10.1016/j.engappai.2025.111425
