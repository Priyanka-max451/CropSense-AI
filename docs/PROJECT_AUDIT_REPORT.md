# CropSense AI — Project Audit Report

**Scope:** the full repository (backend, frontend, cnn, datasets, data, models, docs, tests, configuration).
**Status:** this report describes the project **as it was found**, before the improvements. What was changed is in [FINAL_IMPLEMENTATION_REPORT.md](FINAL_IMPLEMENTATION_REPORT.md).

---

## 1. Architecture (as found)

```
React 18 SPA (frontend/)                      FastAPI (backend/main.py)
  Hero → Option → Analysis → Result  ──POST /predict──►  predict_api.predict_crop
  Compare · History · Chat widget                         ├─ cnn/predict_soil.py   MobileNetV2, 5 classes
                                                          ├─ OpenWeatherMap        temp, humidity, "rainfall"
                                                          ├─ SoilGrids REST        pH, SOC
                                                          ├─ npk_lookup.py         nearest Karnataka profile
                                                          ├─ models/crop_model.pkl Random Forest, 8 features
                                                          └─ history.py            data/predictions_history.json
                                              /chat/*  → backend/rag (FAISS + Gemini/Claude) + backend/soilgrids
```

## 2. Working features

- The FastAPI app started, and `/predict` ran the CNN, then weather and SoilGrids concurrently, then the NPK lookup, then the Random Forest.
- The production Random Forest **was** loaded and used. It had 8 features in the order `[N, P, K, temperature, humidity, ph, rainfall, soil_type_encoded]`, and the inference order matched training.
- The MobileNetV2 soil classifier **was** used in the pipeline, and its class was encoded and passed to the Random Forest.
- XGBoost **was** isolated: a separate model file, used only by `train_xgboost_demo.py` and `compare_models.py`.
- Out-of-range (OOD) detection flagged N, P and K without clipping them.
- The chatbot (RAG plus SoilGrids) had a clean module layout and 22 offline tests.
- The interface was available in 11 languages.

## 3. Critical bugs

| # | Problem | Where | Impact |
|---|---|---|---|
| C1 | The OpenWeatherMap **API key was printed in the request URL** (and part of it on another line) | `predict_api.py:78-79` | Secret leaked into logs |
| C2 | **Rainfall used the last-1-hour rain** (usually 0 mm); the training data uses monthly-scale totals (7–316 mm) | `predict_api.py:89` | Rainfall out of range on almost every request; wrong input to the model |
| C3 | **Fabricated fallbacks**: fixed temperature, humidity, rainfall and pH by latitude band whenever an API failed, presented as data | `_weather_fallback`, `_soil_fallback` | Users saw invented numbers as real |
| C4 | **No NPK coverage limit**: any location (e.g. Delhi, 1,190 km away) received the nearest Karnataka profile; a "Statewide fallback" row at a real coordinate could be matched | `npk_lookup.py` | Wrong inputs outside Karnataka; silent default |
| C5 | **Soil class labels were wrong**: Laterite photos were labelled "clay", Alluvial "loamy", Arid "sandy"; only 200 of 1,189 photos were used; 76% test accuracy on 50 photos | `cnn/prepare_genuine_dataset.py` | Misleading soil output |
| C6 | **The crop dataset's soil column was invented** with a hand-written table, and its labels matched the wrong CNN classes | `create_clean_dataset.py` | The model learned an assumption |
| C7 | TensorFlow inference ran synchronously inside the `async` route | `predict_api.py:365` | One prediction blocked all other requests |
| C8 | History page hard-coded `http://localhost:8000` | `HistoryPage.js` | Broke in any deployment |

## 4. Broken or incomplete features

- `predict_api` raised a plain `ValueError` for invalid soil images, so the API returned 500 instead of 400. Corrupted images also returned 500.
- No upload size limit, and the file type was checked only from the client-supplied `content_type`.
- `CORS allow_origins=["*"]` together with `allow_credentials=True`.
- History: IDs were timestamps (two saves in the same microsecond collided), the whole file was rewritten without locking, and a corrupted file returned an empty list without warning while later saves overwrote it.
- **Print/PDF:** `onload` was attached after `document.write()`, so the print dialog could fail to open, and a blocked pop-up caused a JavaScript error. The README said "jsPDF", which is not used.
- The analysis page progress animation marked steps "done" on timers, before the server had finished.
- The "Manual Input" option promised manual latitude/longitude entry, which did not exist.
- The XGBoost model was stale after retraining, and `xgboost` was missing from `backend/requirements.txt`, which the Dockerfile used.
- The 22 chatbot tests failed in this environment: their dependencies were declared but not installed.

## 5. Misleading UI information

- "Market price", "yield" and "profit" values in `backend/utils.py` had **no source**.
- The comparison page claimed "Good expected market value" and "Suitable for current weather conditions" for **every** top crop, whatever the data said.
- The landing page showed the crop model's accuracy as plain "Accuracy", without saying which model or test set.
- NPK proxies were displayed as if they were the user's own data; Belagavi was mislabelled "published_measured".
- The documentation said probabilities were "not normalised", but the code re-normalised them over the visible crops.

## 6. Model and dataset concerns

- **NPK scale mismatch:** soil-test available-N (202–370 kg/ha) vs the training range (5.5–154). See [KNOWN_LIMITATIONS.md §1](KNOWN_LIMITATIONS.md).
- **Training rows** come from a public benchmark of agro-climatic ranges, not field outcomes.
- **Soil CNN:** small training set, web photos, no field validation.
- **No duplicate check** between training and test images in the old dataset.

## 7. Security concerns

| Problem | Severity |
|---|---|
| API key printed to logs (C1) | High |
| Wildcard CORS with credentials | Medium |
| Unbounded upload size; type taken on trust | Medium |
| Raw exception text returned to clients | Low |
| No authentication on history delete | Low (local demo) — documented |
| `.env` is ignored by git; no secrets found in tracked files | OK |

## 8. Tests (as found)

- `tests/` held about 18 scripts named `test_*`. Most made HTTP calls to a running server or to live APIs *when imported*, so `pytest` stopped at collection with a `ConnectionError`. Several were duplicated in `backend/`.
- There were **no automated tests** for the API contract, input validation, the NPK lookup, OOD detection, history, or weather/SoilGrids failure handling.
- No frontend tests.

## 9. Prioritised improvements

1. Remove secret logging; restrict CORS; limit and validate uploads.
2. Fix the rainfall definition; remove fabricated fallbacks; return explicit "missing inputs" errors; accept soil-test values entered by the user.
3. Add an NPK distance cutoff; label proxies; fix mislabelled reference rows.
4. Rebuild the soil dataset with the correct 7 classes, all photos and duplicate removal; retrain and evaluate on an independent test set.
5. Relabel the crop dataset's soil column to the 7 classes and document it as assigned; retrain the Random Forest and XGBoost; generate evaluation reports.
6. Remove unsourced yield, price and profit values; show sourced MSP; generate explanations from the data.
7. Run TensorFlow off the event loop; preload models; add `/health`; use one error format; add logging.
8. Make history robust (atomic, locked, UUID IDs, tolerant of corruption, sort, clear).
9. Frontend: honest progress, specific error messages, data sources, warnings, an accurate comparison page, a complete PDF report.
10. Automated tests for the backend, frontend and browser end-to-end flow; update the documentation.
