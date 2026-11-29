# Known Limitations

CropSense AI is a decision-support prototype. This page lists where its inputs or models are weaker than they look, and what the software does about each problem. The app shows these points to users as warnings.

---

## 14. Final re-audit status (29 Nov 2026)

- Open-Meteo and Nominatim live probes returned HTTP 200. A direct SoilGrids REST probe timed out once; live WCS and live SoilGrids pytest checks passed.
- OpenWeatherMap, Gemini and Anthropic credentials were unavailable, so provider success is not claimed.
- Docker Compose syntax and the frontend Docker build are verified. A complete backend container build/runtime/persistence test is not yet complete in this environment.
- Shared prediction history has no account isolation and must not be treated as private. This blocks exposing the backend publicly until authentication and per-user authorization are implemented.

---

## 1. NPK: training values and soil-test values may not be on the same scale (critical)

**What the data says**

| | Crop training data (`datasets/Crop_recommendation_clean.csv`) | Karnataka reference profiles (`data/karnataka_main_places_npk_project_ready_v1.csv`) |
|---|---|---|
| What it represents | Not documented by the dataset's publisher. It is widely reused, and its N/P/K are commonly read as nutrient *ratios or requirements* for each crop. | Soil-test **available** nutrients (kg/ha) from published studies |
| N range | 5.5 – 153.8 | 202 – 370 |
| K range | 3.5 – 236.8 | 180 – 390 |

Both columns say "kg/ha", but nothing shows that they measure the same quantity. In an audit of 73 Karnataka locations × 5 weather scenarios (`research/model_behavior_audit/`), **N was outside the training range in 100% of runs and K in 75%**.

**Investigation.** The project's research folders tested two ways to close the gap:
- Calibrating against Soil Health Card (SHC) district data (`research/shc_karnataka/`, `research/shc_calibration/`). SHC publishes only Low/Medium/High *category counts*, not continuous values. Turning those categories into numbers pushed more than 50% of N inputs out of range and shifted 40% of predictions. Conclusion: not suitable for production.
- Rescaling or clipping the values. This was rejected because no validated conversion equation exists between the two quantities. Inventing one would hide the problem rather than solve it.

**What the software does (no invented conversion):**
1. Real values go into the model **unchanged**.
2. A **compatibility layer** (`backend/input_assessment.py`) records each input's source and training range and grades the result:

   | Status | When | Effect |
   |---|---|---|
   | supported | all inputs in range | normal results |
   | caution | only small deviations | results with a note |
   | qualified | a clear deviation | results marked low-reliability |
   | blocked | an input more than one training-range width outside, or ≥ 3 clear deviations | **ranking withheld**; the raw output is shown only on explicit request, labelled "Unvalidated" |

   See [ML_VALIDATION_REPORT.md §3](ML_VALIDATION_REPORT.md). The thresholds are engineering heuristics, not agronomic standards.
3. **Consequence:** with the bundled reference data, Dharwad-area predictions are *qualified*. Hassan and the districts that copy its profile (N = 370 kg/ha) are *blocked*. This is intentional.
4. Users can enter values from their own **soil test report** (N, P, K, pH), which replace the regional estimates and are labelled as theirs. Soil-test values on the available-nutrient scale will usually still be out of range.

**What would actually fix it:** a crop dataset recorded with soil-test available-nutrient values, with real crop outcomes, for Indian conditions.

## 2. The soil type in the crop dataset is assigned, not measured

The original crop dataset has no soil column. `backend/create_clean_dataset.py` assigns one of the 7 soil classes to each row, following standard Indian soil–crop associations. The model therefore *learns those associations* as a prior. With the column, cross-validated accuracy rises from 87.8% to 91.3%, but that gain is not field evidence. See [SOIL_DATASET.md](SOIL_DATASET.md#6-how-soil-type-enters-the-crop-model).

## 3. Rainfall definition

The training data gives rainfall in mm without stating the period. Its values (7–316 mm, median ≈ 94 mm) match a **monthly total**.

- **Before:** the app used OpenWeatherMap's *last-1-hour* rain, which is almost always 0 mm and was out of range on nearly every request.
- **Now:** the app uses the **total precipitation over the past 30 days** from Open-Meteo, and states this definition everywhere it shows rainfall. The 30-day window is an assumption based on the data's range, not a documented match.
- A single 30-day window is still a short-term snapshot. In dry months, rainfall falls below the range typical for many crops. That is shown as "below typical range" in each crop's explanation.

## 4. NPK reference coverage and proxies

- **Karnataka only.** Locations more than `NPK_MAX_DISTANCE_KM` (default 75 km) from any reference place get **no** NPK values. The API then asks for soil-test values instead of borrowing Karnataka numbers. (Before, every location in India silently received the nearest Karnataka profile.)
- **Of 31 reference places, 6 have their own published measurement. 24 are regional proxies** that copy another place's measured profile. Proxies are labelled "regional proxy (copied from another place)", with the source place named in the UI, the report and history.
- The data file had two problems, now fixed:
  - Belagavi was marked `published_measured`, but its note says it uses Dharwad's profile. It is now relabelled `regional_proxy`.
  - A "Statewide fallback" row sat at a real coordinate in central Karnataka with Bengaluru's values, so nearby farms silently matched it. It is now never matched.
- Reference values describe a district or study area, not the user's field.

## 5. Weather and soil pH have no fabricated fallbacks

- **Removed:** the earlier code substituted fixed values by latitude band (for example 28 °C, 75% humidity and 110 mm rain below 23° latitude, and pH 5.8) whenever an API failed. Those values were presented as real.
- **Now:**
  - Weather comes from OpenWeatherMap if a key is set, otherwise from Open-Meteo.
  - pH comes from ISRIC SoilGrids 2.0. That is a **modelled 250 m estimate for 0–5 cm**, not a field measurement.
  - If a value cannot be obtained, the API returns `422 missing_inputs`, lists what is missing and why, and lets the user enter soil-test values.
- SoilGrids has no data for urban, water or rock cells; central Bengaluru is an example.

## 6. Meaning of "confidence"

- **Crop confidence** is the Random Forest's class probability, which measures how many trees agree. By default the 10 fruit and tree crops are hidden. The probabilities shown are re-normalised over the remaining crops, and the raw probability across all 23 crops is shown beside them. Neither number is the chance of a successful harvest.
- When N and K are out of range, raw top probabilities are often under 10%. The app flags recommendations under 20% as weak.
- **Soil confidence** is the CNN's softmax probability. Photos below 30% are rejected, and photos below 60% get a low-confidence warning plus the alternative classes.

## 7. Soil image classifier

- Test accuracy is 85.4% for the raw network and 82.3% for the full pipeline, on 164 web-collected photos ([SOIL_DATASET.md](SOIL_DATASET.md)).
- Alluvial and yellow have few photos and the weakest scores.
- The model has not been validated on field photos taken with a phone.
- The non-soil filter is a set of colour and texture rules. It was tested only on 5 synthetic images, and blurry photos are rejected as "too blurry" rather than identified as non-soil.

## 8. Crop metadata

- **Yield:** none is shown ("Not available"). No verified, citable source is bundled with the project, and the earlier ranges had no source.
- **Market price:** the earlier "market price" and "profit" figures had no source and were removed. The app now shows the **Government of India Minimum Support Price (MSP)** where one exists, with its marketing season and source. MSP is a procurement floor price, not a market price.
  - The bundled MSP values are for Kharif 2024-25, Rabi 2025-26, jute 2024-25 and copra 2024. Check them against the latest CACP/PIB notification.
- **Season and water need** are general guidance for India, not specific to the user's location.

## 9. Other

- **Data sources:** the training dataset rows are a public benchmark of agro-climatic ranges, not field trials. A holdout accuracy of 93.5% measures agreement with that dataset, not real-world success.
- **Translations (measured by `frontend/scripts/i18n-coverage.js`, results in `docs/i18n_coverage.json`):**
  - Hindi and Kannada: 74.1% of the 495 English UI strings are translated; the other 8 languages: 71.9%.
  - Missing strings (mostly added in this revision: results details, comparison, compatibility table, report) fall back to English key by key.
  - The safety-critical disclaimer, status labels and withheld-ranking notice are translated into Hindi and Kannada only. These were AI-drafted and need native-speaker review.
  - Backend-generated sentences (warnings and explanations) are English only.
- **History and authentication:** history is stored in SQLite and survives restarts, but there are **no user accounts**. Everyone using a deployment sees the same history. Add authentication before public use with real farmer data. SQLite suits a single backend instance; use PostgreSQL for several.
- **Rate limiting** is in-memory and applies per backend process.
- **Landing-page image:** replaced with a CC BY 2.0 photo, credited in the footer; the watermarked stock image was removed.
- **Deployment:** tested locally only. See [DEPLOYMENT_GUIDE.md](DEPLOYMENT_GUIDE.md) for host requirements (≥ 3 GB RAM, persistent volume).
