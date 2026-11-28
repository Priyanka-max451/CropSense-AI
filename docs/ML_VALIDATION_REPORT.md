# ML Validation Report

This report covers both models in the live pipeline (the soil CNN and the crop Random Forest), the XGBoost comparison model, and the input-compatibility layer that sits between real-world data and the crop model.

All figures are on **held-out data** and were produced by the scripts named in each section; re-running those scripts reproduces them.

---

## 1. Soil classifier: MobileNetV2, 7 classes

### 1.1 Data
| Item | Value |
|---|---|
| Source | Phantom-fs/Soil-Classification-Dataset, *Original Dataset* (real photos), **CC BY-NC 4.0** |
| Raw photos | 1,189 |
| Removed | 48 exact duplicates (MD5), 36 near-duplicates (difference hash ≤ 4 bits), 6 photos appearing under two classes |
| Used | 1,099 photos, split 70/15/15 **after** de-duplication (`cnn/dataset/manifest.csv`) |

Class distribution:

| Class | Train | Val | Test | Total | Share |
|---|---|---|---|---|---|
| alluvial | 33 | 7 | 7 | 47 | 4.3% |
| arid | 190 | 40 | 40 | 270 | 24.6% |
| black | 156 | 34 | 34 | 224 | 20.4% |
| laterite | 143 | 30 | 30 | 203 | 18.5% |
| mountain | 132 | 28 | 28 | 188 | 17.1% |
| red | 73 | 15 | 15 | 103 | 9.4% |
| yellow | 44 | 10 | 10 | 64 | 5.8% |

The classes are imbalanced (alluvial 47 vs arid 270), so training uses balanced class weights.

### 1.2 Checks on the pipeline itself
| Check | How it is verified |
|---|---|
| RGB conversion, centre crop, 224×224 LANCZOS, `mobilenet_v2.preprocess_input` are identical in training and inference | `tests/test_core.py::test_cnn_preprocessing_matches_training` (pixel-level comparison) |
| Class index ↔ name mapping | Written by training to `models/soil_classes.json` and read by inference. Inference refuses to run if the model's output size differs from the class list. `test_soil_labels_match_cnn_classes` checks that the CNN order equals the crop model's soil encoding. |
| Model loading | `.keras`, then `.h5`, then the optional sklearn fallback. If none is found, the API returns 503 `model_unavailable`; it never returns a fake prediction (`test_missing_model_returns_503`). |
| Confidence | Softmax probability of the chosen class. Photos under 30% are rejected; under 60% the app warns and shows the top two alternatives. |
| Corrupted or irrelevant images | Decode failure → 400 `invalid_image`. Blur, darkness, glare, foliage, sky and synthetic-surface rules → 400 `non_soil_image` (`test_corrupted_image`, `test_non_soil_image_rejected`). |
| Train/test leakage | De-duplication happens before the split, and the training script also drops any training image whose bytes match a test image. |

### 1.3 Results on the independent test set (164 photos; `models/soil_cnn_metrics.json`)

| Metric | Value |
|---|---|
| Accuracy | **85.4%** (140/164) |
| Macro precision / recall / F1 | 0.838 / 0.805 / **0.818** |
| Weighted precision / recall / F1 | 0.857 / 0.854 / **0.853** |
| Balanced accuracy | 0.805 |

| Class | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| alluvial | 0.667 | 0.571 | 0.615 | 7 |
| arid | 0.825 | 0.825 | 0.825 | 40 |
| black | 0.970 | 0.941 | 0.955 | 34 |
| laterite | 0.812 | 0.867 | 0.839 | 30 |
| mountain | 0.812 | 0.929 | 0.867 | 28 |
| red | 1.000 | 0.800 | 0.889 | 15 |
| yellow | 0.778 | 0.700 | 0.737 | 10 |

Confusion matrix (rows show the true class, columns the predicted class; order: alluvial, arid, black, laterite, mountain, red, yellow):
```
[[ 4  1  0  2  0  0  0]
 [ 1 33  1  1  4  0  0]
 [ 1  1 32  0  0  0  0]
 [ 0  0  0 26  2  0  2]
 [ 0  1  0  1 26  0  0]
 [ 0  1  0  2  0 12  0]
 [ 0  3  0  0  0  0  7]]
```

**Through the full production pipeline** (quality checks, colour tie-break and rejection; `tests/evaluate_soil_pipeline.py`): accuracy 82.3%, balanced accuracy 77.2%. 6 of 164 genuine photos were rejected, and all 5 synthetic non-soil images were rejected.

**Not shown by these numbers:**
- Performance on phone photos taken in a field. There is no field validation set.
- Rejection of realistic non-soil photos; the 5 test images are simple synthetic graphics.
- Reliable alluvial and yellow performance: only 7 and 10 test photos.

## 2. Crop recommendation: Random Forest (production)

### 2.1 Schema (identical in training and inference)
| # | Feature | Unit | Source at inference |
|---|---|---|---|
| 1 | N | kg/ha | NPK reference profile or the user's soil test |
| 2 | P | kg/ha | Same |
| 3 | K | kg/ha | Same |
| 4 | temperature | °C | OpenWeatherMap / Open-Meteo, current |
| 5 | humidity | % | Same |
| 6 | ph | pH | SoilGrids 0–5 cm or the user's soil test |
| 7 | rainfall | mm | Open-Meteo, total over the past 30 days |
| 8 | soil_type_encoded | 0–6 | CNN class (alphabetical) |

- No scaling is used; tree models don't need it.
- Missing values are never imputed. A missing input stops the prediction with 422 `missing_inputs`.
- Order is fixed by `FEATURE_ORDER`; `test_crop_model_schema` checks it and the 8 features.

### 2.2 Results: stratified 80/20 split, `random_state=42`, 230 test rows (`backend/retrain_and_evaluate.py`)
| Model | Accuracy | Macro P | Macro R | Macro F1 | Weighted F1 |
|---|---|---|---|---|---|
| **Random Forest, 200 trees (production)** | **93.48%** | 93.77% | 93.48% | 93.29% | 93.29% |
| XGBoost, 100 rounds (comparison only) | 90.00% | 90.97% | 90.00% | 90.06% | 90.06% |

The per-class report and confusion matrix are in [MODEL_BASELINE_RESULTS.md](MODEL_BASELINE_RESULTS.md). The test set is balanced (10 rows per crop), so macro and weighted F1 are equal.

**Why the Random Forest stays in production:** it is more accurate on the same split, and XGBoost offers no evidence-backed advantage. XGBoost lives in its own file; training it does not change `crop_model.pkl`, whose hash was checked before and after.

**Soil-column ablation** (5-fold cross-validation): 87.8% accuracy without the assigned soil column, 91.3% with it. The gain reflects the assigned soil–crop associations, not field evidence.

### 2.3 Output checks
| Check | Test |
|---|---|
| Top 3 sorted in descending order | `test_top3_sorted_and_probabilities_genuine` |
| Raw probability equals `predict_proba` | Same |
| Fruit/tree classes hidden by default; probabilities renormalised and the raw value shown | Same |
| Known rice-like inputs → rice | `test_rice_like_inputs_recommend_rice` |

## 3. Input compatibility layer (`backend/input_assessment.py`)

Real-world inputs may not match the training data. The clearest case is NPK, where soil-test available N is 202–370 kg/ha against a training maximum of 154. This layer records, for every input:

- the value and unit
- its source type: your soil test, a published measurement nearby, a regional proxy, a modelled estimate, live weather, or aggregated weather
- the training range
- a severity level

| Severity | Rule (d = distance outside the range ÷ range width) |
|---|---|
| in range | inside the training min–max |
| moderate | d ≤ 0.25 |
| severe | 0.25 < d ≤ 1.0 |
| extreme | d > 1.0 |

| Overall status | When | Behaviour |
|---|---|---|
| supported | All inputs in range | Normal results |
| caution | Only moderate deviations | Results plus a note |
| qualified | Any severe deviation | Results labelled **low reliability**, with a warning |
| blocked | Any extreme deviation, or ≥ 3 severe | **Ranking withheld.** The raw model output is available only behind an explicit "show unvalidated model output" button, and is labelled *Unvalidated* in the UI, the PDF and history. |

**Rationale for "blocked":** a Random Forest cannot extrapolate. Every value beyond its largest split threshold produces the same prediction as the edge of the training data. An input more than one full range-width outside therefore has no usable influence on the output, and showing a ranking as if it had would mislead.

**These thresholds are engineering heuristics, not agronomic standards.** They can be configured (`OOD_MODERATE_RATIO`, `OOD_BLOCK_RATIO`, `OOD_SEVERE_COUNT_BLOCK`), and `test_assessment_status` checks them. Values are never clipped, rescaled or converted. No validated conversion between the training NPK and soil-test NPK exists, so none is applied (see [KNOWN_LIMITATIONS.md §1](KNOWN_LIMITATIONS.md)).

Observed with the bundled reference data:

| Location | Status | Reason |
|---|---|---|
| Dharwad reference (N 202, K 347) | **qualified** | N and K well outside |
| Hassan reference and the districts that copy it (N 369.7) | **blocked** | N far outside |

In practice, many Karnataka locations will therefore be qualified or blocked until a soil-test-scale training dataset is available. That is the honest outcome.

## 4. Explanations
For each recommended crop:

- Each input is compared with the 5th–95th percentile of that crop's training rows: within, below or above.
- Soil fit comes from the documented soil–crop association table.
- Weather fit counts how many of the 3 weather inputs are in range.

These describe the training data, not field trials, and the UI says so.

## 5. Reproduce
```powershell
python cnn\prepare_genuine_dataset.py; python cnn\train_cnn.py; python tests\evaluate_soil_pipeline.py
python backend\create_clean_dataset.py; python backend\retrain_and_evaluate.py
python backend\train_xgboost_demo.py; python backend\compare_models.py
python -m pytest tests\test_core.py
```
