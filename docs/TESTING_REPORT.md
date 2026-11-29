# Testing Report

Everything below was **actually run** on 29 Nov 2026 on Windows 11, Python 3.13, Node 22 and Chrome. Machine-readable results are in `tests/results/` and isolated browser-validation artifacts are temporary and not committed.

| Suite | Command | Result | Output file |
|---|---|---|---|
| Backend unit + API + chatbot | `HF_HUB_OFFLINE=1 .venv\Scripts\python.exe -m pytest -m "not live" -q` | **95 passed**, 0 failed (2 live tests deselected) | current auth-validation run |
| Live external APIs | `python -m pytest -m live` | **2 passed** | `tests/results/pytest_live_results.xml` |
| Frontend unit (Vitest) | `cd frontend && npm test` | **6 passed** | console |
| Frontend production build | `cd frontend && npm run build` | Compiled successfully; one large-chunk advisory | `frontend/dist/` |
| Frontend dependency audit | `cd frontend && npm ci && npm audit --audit-level=low` | **0 vulnerabilities** | console |
| Browser end-to-end (real backend, live APIs) | isolated copy of `python tests/e2e/run_e2e.py` | **33 / 33 checks passed** | temporary Playwright output |
| Docker build | `docker build -f Dockerfile.backend -t cropsense-render-validation .` | **Not completed**: local build stalled during CPU PyTorch dependency installation; no current image verified | current deployment-validation run |
| Docker runtime | Compose/direct `docker run` | **Not verified** for the current source; model load and SQLite persistence in the Render-shaped container remain unproven | current deployment-validation run |
| Soil classifier, full pipeline | `python tests/evaluate_soil_pipeline.py` | 82.3% accuracy on 164 test photos; 5/5 non-soil rejected | `tests/results/soil_pipeline_eval.json` |
| Crop model evaluation | `python backend/retrain_and_evaluate.py` | 93.48% holdout accuracy, macro F1 93.29% | `docs/MODEL_BASELINE_RESULTS.md` |
| RF vs XGBoost comparison | `python backend/compare_models.py` | RF 93.48% / XGB 90.00% (same split) | `backend/model_comparison_results.json` |

## 1. Backend tests: core, API and chatbot suites

External weather and SoilGrids calls are mocked: either the fetch functions are replaced, or `httpx.MockTransport` serves fixed responses. The **real** CNN and Random Forest models are used.

| Area | Tests |
|---|---|
| API health | `/` and `/health` (model availability, no secret values), CORS allows only configured origins |
| Invalid requests | Missing fields (422), invalid coordinates (422), unsupported type (415), content not matching declared type (415), file too large (413), corrupted image (400 `invalid_image`) |
| Non-soil images | CNN-level and API-level rejection |
| Valid prediction | 200 response; 3 crops sorted by confidence; soil alternatives; feature order; NPK source; rainfall definition; disclaimer; saved to history |
| Missing model files | Crop model path removed → 503 `model_unavailable` |
| CNN inference | Output classes, alternatives, probabilities sum to 1; preprocessing identical to training (pixel-level) |
| NPK lookup | Haversine against a known distance; measured vs proxy labelling; Delhi → not available (no silent default); placeholder row never matched; invalid coordinates |
| Unknown locations | API → 422 `missing_inputs` asking for N/P/K; works when the user supplies soil-test values |
| Weather API failure | Invalid key (401) → Open-Meteo used; rate limit (429); timeouts → `None`, never invented values; 30-day rainfall, not hourly |
| SoilGrids timeout | Timeout and null cells → `None` with reason; API asks for pH; user-entered pH works |
| OOD detection | In-range → no warning; out-of-range flagged **without clipping**; ranges match the dataset |
| Top-3 sorting | Descending order; raw probabilities equal `predict_proba`; fruit exclusion; known rice profile → rice |
| Explanations / metadata | Factors compared with the crop's training range; soil fit; no invented yield or price; MSP has season and source |
| Prediction history | Save, filter, sort (date both ways, crop), delete, clear; corrupted file is moved aside, not crashed on; malformed records skipped; filenames stripped of path components |
| Production history access | Every history endpoint denies anonymous callers; valid admin login permits access; logout revokes the cookie; non-development config rejects missing secrets; login is rate-limited; credentialed CORS allows an explicitly configured origin |

## 2. Chatbot tests: `tests/test_rag_chatbot.py` (25 + 2 live)

These existed before and are unchanged. They failed earlier only because `sentence-transformers` and FAISS were not installed, and later because of a Pydantic/LangSmith version conflict (`FeedbackConfigSchema`). Both are fixed: the dependencies are installed and `pydantic>=2.10` is pinned in `requirements.txt`.

## 3. Frontend tests: `frontend/src/__tests__/report.test.js` (6)

- The PDF/print report contains every required section and real values, and shows "Not available" for missing MSP.
- Data is HTML-escaped (`<script>` in a location name is neutralised).
- Missing fields never render `undefined` or `NaN`.
- A blocked pop-up is handled (alert instead of a crash).
- API errors map to clear messages by `code` (network, timeout, missing inputs, file too large, non-soil, model unavailable).

## 4. End-to-end browser test: `tests/e2e/run_e2e.py`

This drives the installed Chrome (headless), with GPS granted at 15.50 N, 75.10 E (farmland near Dharwad), against the running backend and frontend dev server. The backend calls live Open-Meteo and SoilGrids.

| # | Check | Result |
|---|---|---|
| 1 | Landing page renders | PASS |
| 2 | Non-soil photo rejected with a message ("Image too blurry…") | PASS |
| 3 | Real black-soil photo → results (7.7 s in the final run; 4.7–20.5 s across runs) | PASS |
| 4–10 | Results show soil type, data sources, rainfall definition, NPK units, disclaimer, 3 crop cards; no "profit" claims | PASS |
| 11–15 | "Download PDF" opens the report with data sources, disclaimer, units and the crop comparison | PASS |
| 16–17 | Comparison shows soil suitability and limitations; missing yield labelled | PASS |
| 18–19 | History lists the prediction; details expand | PASS |
| 20 | Mobile (390 px) landing page has no horizontal overflow | PASS |
| 21 | No unexpected browser console errors or failed HTTP requests (only the deliberate 400 from step 2) | PASS |

Two first-run failures were problems in the test script, not the app, and were fixed:
- A text check didn't allow for uppercase CSS labels.
- The script waited for `networkidle`, which never happens with the dev server's hot-reload connection.

## 5. Manual live checks (curl against the running backend)

| Scenario | Response |
|---|---|
| Dharwad farm + black soil photo | 200: soil Black 97.9%, Open-Meteo weather, 30-day rainfall, SoilGrids pH 7.3, Dharwad measured NPK (10.9 km), N/K OOD warning, top 3 Cotton/Chickpea/Wheat (varies with live weather) |
| Delhi (outside coverage) | 422 `missing_inputs`: no NPK reference within 75 km (nearest 1,190 km); SoilGrids has no pH for the urban cell |
| Corrupted JPEG | 400 `invalid_image` |
| GIF upload | 415 `unsupported_format` |
| Latitude 99 | 422 `invalid_request` |
| Sky image | 400 `non_soil_image` |
| `/chat` (no LLM key) | Offline mode: SoilGrids summary plus relevant knowledge-base passages |

## 6. Not tested / limitations of testing

- **OpenWeatherMap with a real key:** no key was available. Its success, 401 and 429 paths are covered with mocked responses only.
- **Gemini/Claude chatbot replies:** no keys; only offline mode was exercised.
- **Real field photos from a phone:** not available. Soil accuracy is measured on web-collected photos.
- **Tablet layout and the browser print dialog** were not checked visually. The report HTML was verified; the print step is the browser's own.
- **Legacy scripts** in `tests/manual/` call a running server or encode the old 5-class behaviour, so they are kept for reference and not run.

## 7. Current deployment-validation status

- The project virtual environment is Python 3.13.9 with scikit-learn 1.9.1, TensorFlow 2.21.0, and CPU PyTorch 2.15.0. Both real models loaded: the Random Forest reports 8 input features and 23 classes; MobileNetV2 reports 7 output classes. A sample feature vector produced a crop class. The full backend test run passed with the cached chatbot embedding model in offline mode: 95 passed and 2 live tests excluded.
- A local Uvicorn HTTP run returned `GET /health` HTTP 200 with `"status":"ok"`, both model `loaded` values true, and SQLite `ok:true`. Its SQLite file was placed under the OS temporary directory, not the repository's user-data database.
- `npm ci` in `frontend/` succeeded; Vitest passed **6/6**, the Vite production build succeeded (with a large-chunk advisory), and npm reported **0 vulnerabilities**.
- The public Vercel frontend returned HTTP 200. Vercel production has no environment variables configured, so `VITE_API_URL` is unset.
- History routes now require a single-administrator session outside development; this is one shared admin history, not per-user accounts.
- Focused history-auth tests cover anonymous denial, admin login/session cookie, authenticated access, logout, and missing non-development secrets. Credentialed CORS behavior was checked against an allowed development origin.
- No Render service deployment or verified public backend URL is available; no Vercel production `VITE_API_URL` is configured. The current source has not completed a fresh Docker build or container persistence test.

## How to run everything

```powershell
python -m pytest                      # backend (≈8 min first run: builds the chatbot index)
python -m pytest -m live              # live SoilGrids tests (network)
cd frontend; npm test; npm run build; cd ..
# with backend (uvicorn) and frontend (npm start) running:
python tests/e2e/run_e2e.py           # needs: pip install playwright, and Google Chrome
python tests/evaluate_soil_pipeline.py
```
