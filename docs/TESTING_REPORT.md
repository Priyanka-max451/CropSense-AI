# Testing Report

Everything below was **actually run** on 27 Nov 2026 on Windows 11, Python 3.13, Node 22 and Chrome. Machine-readable results are in `tests/results/`.

| Suite | Command | Result | Output file |
|---|---|---|---|
| Backend unit + API + chatbot | `python -m pytest` | **73 passed**, 0 failed (2 live tests deselected) | `tests/results/pytest_results.xml` |
| Live external APIs | `python -m pytest -m live` | **2 passed** | `tests/results/pytest_live_results.xml` |
| Frontend unit (Jest) | `cd frontend && npm test` | **5 passed** | console |
| Frontend production build | `cd frontend && npm run build` | Compiled successfully, 0 warnings | `frontend/build/` |
| Browser end-to-end (real backend, live APIs) | `python tests/e2e/run_e2e.py` | **21 / 21 checks passed** | `tests/results/e2e_results.json`, screenshots in `docs/assets/screenshots/` |
| Soil classifier, full pipeline | `python tests/evaluate_soil_pipeline.py` | 82.3% accuracy on 164 test photos; 5/5 non-soil rejected | `tests/results/soil_pipeline_eval.json` |
| Crop model evaluation | `python backend/retrain_and_evaluate.py` | 93.48% holdout accuracy, macro F1 93.29% | `docs/MODEL_BASELINE_RESULTS.md` |
| RF vs XGBoost comparison | `python backend/compare_models.py` | RF 93.48% / XGB 90.00% (same split) | `backend/model_comparison_results.json` |

## 1. Backend tests: `tests/test_core.py` (31) and `tests/test_api.py` (17)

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

## 2. Chatbot tests: `tests/test_rag_chatbot.py` (25 + 2 live)

These existed before and are unchanged. They failed earlier only because `sentence-transformers` and FAISS were not installed, and later because of a Pydantic/LangSmith version conflict (`FeedbackConfigSchema`). Both are fixed: the dependencies are installed and `pydantic>=2.10` is pinned in `requirements.txt`.

## 3. Frontend tests: `frontend/src/__tests__/report.test.js` (5)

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

## How to run everything

```powershell
python -m pytest                      # backend (≈8 min first run: builds the chatbot index)
python -m pytest -m live              # live SoilGrids tests (network)
cd frontend; npm test; npm run build; cd ..
# with backend (uvicorn) and frontend (npm start) running:
python tests/e2e/run_e2e.py           # needs: pip install playwright, and Google Chrome
python tests/evaluate_soil_pipeline.py
```
