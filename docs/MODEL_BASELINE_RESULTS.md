# CropSense AI — Crop Recommendation Model Baseline Results

**Document Version:** 1.0 (Stable Baseline Retraining)  
**Model Algorithm:** Random Forest Classifier (`sklearn.ensemble.RandomForestClassifier`)  
**Random Seed:** `42` (Strictly Reproducible)  
**Date of Evaluation:** September 2026  
**Scope:** Phase 6 Final Baseline Retraining and Rigorous Evaluation  

---

## 1. Executive Summary

This document records the official baseline performance metrics for the CropSense AI crop recommendation model retrained in Phase 6. The model uses the clean, agronomically validated dataset (`Crop_recommendation_clean.csv`) created in Phase 5, which resolved the critical legacy defect of having 0 red soil training samples and eliminated artificial single-feature label leakage.

- **Overall Test Accuracy:** **93.48%** (215/230 correct on holdout set)
- **Macro-Averaged Precision:** **93.77%**
- **Macro-Averaged Recall:** **93.48%**
- **Macro-Averaged F1-Score:** **93.29%**
- **Weighted F1-Score:** **93.29%**
- **Zero Data Leakage:** Train and test index partitions are verified strictly disjoint (Train ∩ Test = ∅, 0 overlapping indices).

---

## 2. Dataset Information & Split Protocol

- **Source File:** `datasets/Crop_recommendation_clean.csv`
- **Total Dataset Size:** 1150 observations
- **Number of Target Classes:** 23 distinct crops
- **Class Balance:** Perfectly balanced — exactly **50 samples per class** across all 23 classes.
- **Train/Test Split:** Stratified 80/20 split (`train_size=920`, `test_size=230`).
- **Holdout Test Balance:** Exactly **10 test samples per class** across all 23 classes.
- **Random State Seed:** `42`

### Feature Vector Definition (Strict Input Order)

| Index | Feature Name | Physical Unit | Description | Valid Physical Range |
|---|---|---|---|---|
| 0 | `N` | kg/ha | Soil available Nitrogen | 5.53 – 153.79 |
| 1 | `P` | kg/ha | Soil available Phosphorus | 3.30 – 177.91 |
| 2 | `K` | kg/ha | Soil available Potassium | 3.54 – 236.77 |
| 3 | `temperature` | °C | Ambient mean temperature | 11.54 – 40.50 |
| 4 | `humidity` | % | Relative humidity | 1.76 – 100.00 |
| 5 | `ph` | Dimensionless (0–14) | Soil pH | 4.90 – 7.76 |
| 6 | `rainfall` | mm | Mean seasonal precipitation | 7.39 – 315.58 |
| 7 | `soil_type_encoded` | Ordinal int (0–6) | Categorical soil type (assigned, not measured; see backend/create_clean_dataset.py) | 0=alluvial, 1=arid, 2=black, 3=laterite, 4=mountain, 5=red, 6=yellow |

---

## 3. Model Hyperparameters & Configuration

```python
RandomForestClassifier(
    n_estimators=200,
    criterion='gini',
    max_depth=None,
    min_samples_split=2,
    min_samples_leaf=1,
    bootstrap=True,
    random_state=42,
    n_jobs=-1
)
```

---

## 4. Primary Performance Metrics

| Metric | Score | Interpretation |
|---|---|---|
| **Overall Accuracy** | **93.48%** | 215 of 230 test samples predicted correctly |
| **Macro-Averaged Precision** | **93.77%** | Unweighted mean precision across all 23 classes |
| **Macro-Averaged Recall** | **93.48%** | Unweighted mean recall across all 23 classes |
| **Macro-Averaged F1-Score** | **93.29%** | Balanced harmonic mean across all 23 classes |
| **Weighted F1-Score** | **93.29%** | Support-weighted harmonic mean across all classes |

---

## 5. Per-Class Classification Report

| Crop Class | Precision | Recall | F1-Score | Support | Agronomic Benchmark & Key Soil Compatibility |
|---|---|---|---|---|---|
| **Apple** | 1.0000 (100.0%) | 1.0000 (100.0%) | 1.0000 (100.0%) | 10 | Temperate loamy soils; high P & K requirement |
| **Banana** | 1.0000 (100.0%) | 0.9000 (90.0%) | 0.9474 (94.7%) | 10 | Heavy alluvial clay / fertile loams; high moisture demand |
| **Blackgram** | 1.0000 (100.0%) | 1.0000 (100.0%) | 1.0000 (100.0%) | 10 | Red loams, alluvial, and medium black soils; pulse staple |
| **Chickpea** | 1.0000 (100.0%) | 1.0000 (100.0%) | 1.0000 (100.0%) | 10 | North Karnataka black vertisols; cool rabi season legume |
| **Coconut** | 1.0000 (100.0%) | 1.0000 (100.0%) | 1.0000 (100.0%) | 10 | Coastal sands and interior red loams; high humidity requirement |
| **Coffee** | 1.0000 (100.0%) | 0.9000 (90.0%) | 0.9474 (94.7%) | 10 | Western Ghats forest loamy hill laterites; high altitude/rainfall |
| **Cotton** | 0.8333 (83.3%) | 1.0000 (100.0%) | 0.9091 (90.9%) | 10 | Deep black vertisols ('regur') of Northern transition belt |
| **Grapes** | 1.0000 (100.0%) | 1.0000 (100.0%) | 1.0000 (100.0%) | 10 | Well-drained sandy loams and red loams (Bijapur/Bengaluru) |
| **Jute** | 0.9091 (90.9%) | 1.0000 (100.0%) | 0.9524 (95.2%) | 10 | Deep clayey alluvial soils; standing water tolerant |
| **Kidneybeans** | 0.8333 (83.3%) | 1.0000 (100.0%) | 0.9091 (90.9%) | 10 | Rich fertile black/loamy soils; moderate rainfall |
| **Lentil** | 1.0000 (100.0%) | 1.0000 (100.0%) | 1.0000 (100.0%) | 10 | Moisture-retentive black vertisols; rabi season legume |
| **Maize** | 0.7000 (70.0%) | 0.7000 (70.0%) | 0.7000 (70.0%) | 10 | Red sandy loams and black soils; major Karnataka cereal |
| **Mango** | 1.0000 (100.0%) | 1.0000 (100.0%) | 1.0000 (100.0%) | 10 | Deep well-drained red lateritic and loamy soils |
| **Mothbeans** | 0.8333 (83.3%) | 0.5000 (50.0%) | 0.6250 (62.5%) | 10 | Drought-hardy legume on red and sandy soils |
| **Mungbean** | 0.7500 (75.0%) | 0.9000 (90.0%) | 0.8182 (81.8%) | 10 | Short-duration pulse on red loams and black soils |
| **Muskmelon** | 1.0000 (100.0%) | 0.9000 (90.0%) | 0.9474 (94.7%) | 10 | Warm sandy riverbeds and sandy loam soils |
| **Orange** | 1.0000 (100.0%) | 1.0000 (100.0%) | 1.0000 (100.0%) | 10 | Well-drained aerated loams and red gravelly loams (Kodagu) |
| **Papaya** | 1.0000 (100.0%) | 1.0000 (100.0%) | 1.0000 (100.0%) | 10 | Well-drained sandy loams and rich red soils; sensitive to waterlogging |
| **Pigeonpeas** | 1.0000 (100.0%) | 1.0000 (100.0%) | 1.0000 (100.0%) | 10 | Red soils (Tumakuru/Kolar) & black soils (Kalaburagi 'Tur bowl') |
| **Pomegranate** | 1.0000 (100.0%) | 1.0000 (100.0%) | 1.0000 (100.0%) | 10 | Deep well-drained loams and light black soils (Bagalkot/Koppal) |
| **Rice** | 1.0000 (100.0%) | 0.9000 (90.0%) | 0.9474 (94.7%) | 10 | Heavy wetland clay soils; standing water puddled fields |
| **Watermelon** | 0.9091 (90.9%) | 1.0000 (100.0%) | 0.9524 (95.2%) | 10 | Warm sandy soils and alluvial riverbed tracts |
| **Wheat** | 0.8000 (80.0%) | 0.8000 (80.0%) | 0.8000 (80.0%) | 10 | Moisture-retentive heavy black vertisols; rabi cereal |

---

## 6. Feature Importance Analysis (MDI / Gini Criterion)

The Random Forest Mean Decrease in Impurity (MDI) analysis indicates which environmental and soil features drive the tree splits:

| Rank | Feature | Importance Score | Percentage | Primary Agronomic Role |
|---|---|---|---|---|
| 1 | `rainfall` | 0.1723 | 17.23% | Moisture availability boundary separates wetland crops (rice, jute) from arid pulses/melons |
| 2 | `humidity` | 0.1574 | 15.74% | Atmospheric vapor pressure boundary separates dry pulses (chickpea) from tropical fruits |
| 3 | `P` | 0.1500 | 15.00% | Phosphorus separates heavy pulse/orchard feeders from light cereals |
| 4 | `N` | 0.1487 | 14.87% | Nitrogen separates high-biomass foliage crops (cotton, banana, maize) from legumes |
| 5 | `K` | 0.1458 | 14.58% | Potassium threshold separates orchard fruits (apple, grapes) from field grains |
| 6 | `ph` | 0.0851 | 8.51% | Acid-base soil envelope constraints |
| 7 | `temperature` | 0.0775 | 7.75% | Thermal threshold separates temperate mountain crops (apple) from tropical species |
| 8 | `soil_type_encoded` | 0.0633 | 6.33% | Physical soil drainage, texture class, and root penetration compatibility |

---

## 7. Confusion Matrix

The 23-class confusion matrix on the 230-sample holdout test set (10 samples per row/class):

```
          app ban bla chi coc cof cot gra jut kid len mai man mot mun mus ora pap pig pom ric wat whe
apple      10   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0
banana      0   9   0   0   0   0   0   0   0   0   0   1   0   0   0   0   0   0   0   0   0   0   0
blackgram   0   0  10   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0
chickpea    0   0   0  10   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0
coconut     0   0   0   0  10   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0
coffee      0   0   0   0   0   9   1   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0
cotton      0   0   0   0   0   0  10   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0
grapes      0   0   0   0   0   0   0  10   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0
jute        0   0   0   0   0   0   0   0  10   0   0   0   0   0   0   0   0   0   0   0   0   0   0
kidneybea   0   0   0   0   0   0   0   0   0  10   0   0   0   0   0   0   0   0   0   0   0   0   0
lentil      0   0   0   0   0   0   0   0   0   0  10   0   0   0   0   0   0   0   0   0   0   0   0
maize       0   0   0   0   0   0   1   0   0   0   0   7   0   0   0   0   0   0   0   0   0   0   2
mango       0   0   0   0   0   0   0   0   0   0   0   0  10   0   0   0   0   0   0   0   0   0   0
mothbeans   0   0   0   0   0   0   0   0   0   2   0   0   0   5   3   0   0   0   0   0   0   0   0
mungbean    0   0   0   0   0   0   0   0   0   0   0   0   0   1   9   0   0   0   0   0   0   0   0
muskmelon   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   9   0   0   0   0   0   1   0
orange      0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0  10   0   0   0   0   0   0
papaya      0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0  10   0   0   0   0   0
pigeonpea   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0  10   0   0   0   0
pomegrana   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0  10   0   0   0
rice        0   0   0   0   0   0   0   0   1   0   0   0   0   0   0   0   0   0   0   0   9   0   0
watermelo   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0   0  10   0
wheat       0   0   0   0   0   0   0   0   0   0   0   2   0   0   0   0   0   0   0   0   0   0   8
```

### Confusion Analysis & Misclassifications:
- **Perfectly classified (15 of 23 crops):** `apple`, `blackgram`, `chickpea`, `coconut`, `cotton`, `grapes`, `jute`, `kidneybeans`, `lentil`, `mango`, `orange`, `papaya`, `pigeonpeas`, `pomegranate`, `watermelon`.
- **Confusions (true → predicted):**
  - `mothbeans` → `mungbean`: 3 sample(s)
  - `wheat` → `maize`: 2 sample(s)
  - `mothbeans` → `kidneybeans`: 2 sample(s)
  - `maize` → `wheat`: 2 sample(s)
  - `rice` → `jute`: 1 sample(s)
  - `muskmelon` → `watermelon`: 1 sample(s)
  - `mungbean` → `mothbeans`: 1 sample(s)
  - `maize` → `cotton`: 1 sample(s)
  - `coffee` → `cotton`: 1 sample(s)
  - `banana` → `maize`: 1 sample(s)

---

## 8. Defensibility & Boundary Conditions

1. **Absence of Regional Multiplier Hacks in Training:** The training procedure is purely data-driven. No synthetic post-processing multipliers or arbitrary regional multipliers are used during training or tree splitting.
2. **Soil Classes:** The soil column uses the 7 classes of the soil image CNN (alluvial: 350, arid: 110, black: 225, laterite: 98, mountain: 110, red: 215, yellow: 42 rows). These labels are assigned from standard Indian soil–crop associations, not measured per sample, so the model learns them as a prior.
3. **Holdout Result:** Accuracy 93.48% on 230 held-out samples (stratified 80/20 split). Rows of the source dataset are themselves synthetic agro-climatic ranges, so field accuracy will be lower.
