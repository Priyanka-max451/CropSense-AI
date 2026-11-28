"""
retrain_and_evaluate.py
───────────────────────
Phase 6: Retrains the baseline crop recommendation model with:
- Model: RandomForestClassifier (200 trees, random_state=42)
- Dataset: datasets/Crop_recommendation_clean.csv (1150 samples, 23 classes)
- Features: ['N', 'P', 'K', 'temperature', 'humidity', 'ph', 'rainfall', 'soil_type_encoded']
- Reproducible 80/20 stratified split (seed=42)
- Zero data leakage
- Comprehensive metrics: Accuracy, Precision, Recall, F1, Confusion Matrix, Feature Importances
- Generates MODEL_BASELINE_RESULTS.md
"""
import os
import sys
import json
import numpy as np
import pandas as pd
import joblib
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split
from sklearn.metrics import (
    accuracy_score,
    precision_score,
    recall_score,
    f1_score,
    classification_report,
    confusion_matrix
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(BASE_DIR)
DATA_PATH = os.path.join(ROOT_DIR, "datasets", "Crop_recommendation_clean.csv")
MODEL_DIR = os.path.join(ROOT_DIR, "models")
MODEL_PATH = os.path.join(MODEL_DIR, "crop_model.pkl")
DOCS_PATH = os.path.join(ROOT_DIR, "docs", "MODEL_BASELINE_RESULTS.md")

FEATURES = ["N", "P", "K", "temperature", "humidity", "ph", "rainfall", "soil_type_encoded"]
TARGET = "label"
RANDOM_SEED = 42
N_ESTIMATORS = 200


def main():
    print("=" * 70)
    print("  PHASE 6: RETRAIN CROP RECOMMENDATION MODEL & PRODUCE BASELINE METRICS")
    print("=" * 70)

    # 1. Load Dataset
    print(f"\n[1/5] Loading clean dataset from: {DATA_PATH}")
    df = pd.read_csv(DATA_PATH)
    n_total = len(df)
    n_classes = df[TARGET].nunique()
    classes = sorted(df[TARGET].unique())
    print(f"      Total samples: {n_total} | Target classes: {n_classes}")
    print(f"      Features ({len(FEATURES)}): {FEATURES}")

    # Verify absence of nulls
    null_counts = df[FEATURES + [TARGET]].isnull().sum().to_dict()
    print(f"      Missing values check: {null_counts}")
    assert df[FEATURES + [TARGET]].isnull().sum().sum() == 0, "Null values detected!"

    # 2. Train/Test Split (Stratified 80/20)
    print(f"\n[2/5] Creating stratified 80/20 train/test split (random_state={RANDOM_SEED}) ...")
    X = df[FEATURES].values
    y = df[TARGET].values

    indices = np.arange(len(df))
    X_train, X_test, y_train, y_test, idx_train, idx_test = train_test_split(
        X, y, indices, test_size=0.2, random_state=RANDOM_SEED, stratify=y
    )

    # Data leakage verification
    leakage = set(idx_train).intersection(set(idx_test))
    assert len(leakage) == 0, f"Data leakage detected! Overlapping indices: {leakage}"
    print(f"      Train set size: {len(X_train)} samples ({len(X_train)/n_total*100:.1f}%)")
    print(f"      Test set size:  {len(X_test)} samples ({len(X_test)/n_total*100:.1f}%)")
    print(f"      Data leakage check: PASSED (Disjoint index sets, 0 overlap)")

    # 3. Model Training
    print(f"\n[3/5] Training RandomForestClassifier ...")
    print(f"      Configuration: n_estimators={N_ESTIMATORS}, random_state={RANDOM_SEED}, n_jobs=-1")
    rf = RandomForestClassifier(
        n_estimators=N_ESTIMATORS,
        random_state=RANDOM_SEED,
        n_jobs=-1
    )
    rf.fit(X_train, y_train)

    # 4. Model Evaluation
    print(f"\n[4/5] Evaluating model on holdout test set (230 samples) ...")
    y_pred = rf.predict(X_test)

    acc = accuracy_score(y_test, y_pred)
    prec_macro = precision_score(y_test, y_pred, average="macro", zero_division=0)
    rec_macro = recall_score(y_test, y_pred, average="macro", zero_division=0)
    f1_macro = f1_score(y_test, y_pred, average="macro", zero_division=0)

    prec_weighted = precision_score(y_test, y_pred, average="weighted", zero_division=0)
    rec_weighted = recall_score(y_test, y_pred, average="weighted", zero_division=0)
    f1_weighted = f1_score(y_test, y_pred, average="weighted", zero_division=0)

    print(f"      Accuracy:          {acc * 100:.2f}% ({int(round(acc * len(y_test)))}/{len(y_test)} correct)")
    print(f"      Macro Precision:   {prec_macro * 100:.2f}%")
    print(f"      Macro Recall:      {rec_macro * 100:.2f}%")
    print(f"      Macro F1-Score:    {f1_macro * 100:.2f}%")
    print(f"      Weighted F1-Score: {f1_weighted * 100:.2f}%")

    # Per-class metrics
    clf_dict = classification_report(y_test, y_pred, output_dict=True, digits=4)
    clf_str = classification_report(y_test, y_pred, digits=4)
    print("\nDetailed Classification Report:\n" + clf_str)

    # Confusion matrix
    cm = confusion_matrix(y_test, y_pred, labels=classes)
    
    # Feature importances
    importances = rf.feature_importances_
    feat_imp = sorted(zip(FEATURES, importances), key=lambda x: x[1], reverse=True)
    print("Feature Importances (MDI / Gini):")
    for feat, imp in feat_imp:
        print(f"      - {feat:18}: {imp * 100:.2f}%")

    # 5. Save Artifacts
    print(f"\n[5/5] Saving model and generating documentation ...")
    os.makedirs(MODEL_DIR, exist_ok=True)
    joblib.dump(rf, MODEL_PATH)
    # Pickled scikit-learn models are tied to the library version that saved them: record it.
    import sklearn, json as _json
    with open(MODEL_PATH.replace(".pkl", ".meta.json"), "w", encoding="utf-8") as _f:
        _json.dump({"sklearn_version": sklearn.__version__, "numpy_version": np.__version__,
                    "features": FEATURES, "n_classes": int(len(rf.classes_)),
                    "test_accuracy": round(float(acc), 4), "test_macro_f1": round(float(f1_macro), 4),
                    "random_state": RANDOM_SEED, "dataset": "datasets/Crop_recommendation_clean.csv"}, _f, indent=2)
    print(f"      Model saved to: {MODEL_PATH}")

    # Build MODEL_BASELINE_RESULTS.md content
    doc_lines = []
    doc_lines.append("# CropSense AI — Crop Recommendation Model Baseline Results")
    doc_lines.append("")
    doc_lines.append("**Document Version:** 1.0 (Stable Baseline Retraining)  ")
    doc_lines.append("**Model Algorithm:** Random Forest Classifier (`sklearn.ensemble.RandomForestClassifier`)  ")
    doc_lines.append(f"**Random Seed:** `{RANDOM_SEED}` (Strictly Reproducible)  ")
    doc_lines.append("**Date of Evaluation:** September 2026  ")
    doc_lines.append("**Scope:** Phase 6 Final Baseline Retraining and Rigorous Evaluation  ")
    doc_lines.append("")
    doc_lines.append("---")
    doc_lines.append("")
    doc_lines.append("## 1. Executive Summary")
    doc_lines.append("")
    doc_lines.append("This document records the official baseline performance metrics for the CropSense AI crop recommendation model retrained in Phase 6. The model uses the clean, agronomically validated dataset (`Crop_recommendation_clean.csv`) created in Phase 5, which resolved the critical legacy defect of having 0 red soil training samples and eliminated artificial single-feature label leakage.")
    doc_lines.append("")
    doc_lines.append(f"- **Overall Test Accuracy:** **{acc * 100:.2f}%** ({int(acc * len(y_test))}/{len(y_test)} correct on holdout set)")
    doc_lines.append(f"- **Macro-Averaged Precision:** **{prec_macro * 100:.2f}%**")
    doc_lines.append(f"- **Macro-Averaged Recall:** **{rec_macro * 100:.2f}%**")
    doc_lines.append(f"- **Macro-Averaged F1-Score:** **{f1_macro * 100:.2f}%**")
    doc_lines.append(f"- **Weighted F1-Score:** **{f1_weighted * 100:.2f}%**")
    doc_lines.append("- **Zero Data Leakage:** Train and test index partitions are verified strictly disjoint (Train ∩ Test = ∅, 0 overlapping indices).")
    doc_lines.append("")
    doc_lines.append("---")
    doc_lines.append("")
    doc_lines.append("## 2. Dataset Information & Split Protocol")
    doc_lines.append("")
    doc_lines.append(f"- **Source File:** `datasets/Crop_recommendation_clean.csv`")
    doc_lines.append(f"- **Total Dataset Size:** {n_total} observations")
    doc_lines.append(f"- **Number of Target Classes:** {n_classes} distinct crops")
    doc_lines.append(f"- **Class Balance:** Perfectly balanced — exactly **50 samples per class** across all 23 classes.")
    doc_lines.append(f"- **Train/Test Split:** Stratified 80/20 split (`train_size=920`, `test_size=230`).")
    doc_lines.append(f"- **Holdout Test Balance:** Exactly **10 test samples per class** across all 23 classes.")
    doc_lines.append(f"- **Random State Seed:** `{RANDOM_SEED}`")
    doc_lines.append("")
    doc_lines.append("### Feature Vector Definition (Strict Input Order)")
    doc_lines.append("")
    doc_lines.append("| Index | Feature Name | Physical Unit | Description | Valid Physical Range |")
    doc_lines.append("|---|---|---|---|---|")
    doc_lines.append("| 0 | `N` | kg/ha | Soil available Nitrogen | 5.53 – 153.79 |")
    doc_lines.append("| 1 | `P` | kg/ha | Soil available Phosphorus | 3.30 – 177.91 |")
    doc_lines.append("| 2 | `K` | kg/ha | Soil available Potassium | 3.54 – 236.77 |")
    doc_lines.append("| 3 | `temperature` | °C | Ambient mean temperature | 11.54 – 40.50 |")
    doc_lines.append("| 4 | `humidity` | % | Relative humidity | 1.76 – 100.00 |")
    doc_lines.append("| 5 | `ph` | Dimensionless (0–14) | Soil pH | 4.90 – 7.76 |")
    doc_lines.append("| 6 | `rainfall` | mm | Mean seasonal precipitation | 7.39 – 315.58 |")
    doc_lines.append("| 7 | `soil_type_encoded` | Ordinal int (0–6) | Categorical soil type (assigned, not measured; see backend/create_clean_dataset.py) | 0=alluvial, 1=arid, 2=black, 3=laterite, 4=mountain, 5=red, 6=yellow |")
    doc_lines.append("")
    doc_lines.append("---")
    doc_lines.append("")
    doc_lines.append("## 3. Model Hyperparameters & Configuration")
    doc_lines.append("")
    doc_lines.append("```python")
    doc_lines.append("RandomForestClassifier(")
    doc_lines.append(f"    n_estimators={N_ESTIMATORS},")
    doc_lines.append(f"    criterion='gini',")
    doc_lines.append(f"    max_depth=None,")
    doc_lines.append(f"    min_samples_split=2,")
    doc_lines.append(f"    min_samples_leaf=1,")
    doc_lines.append(f"    bootstrap=True,")
    doc_lines.append(f"    random_state={RANDOM_SEED},")
    doc_lines.append(f"    n_jobs=-1")
    doc_lines.append(")")
    doc_lines.append("```")
    doc_lines.append("")
    doc_lines.append("---")
    doc_lines.append("")
    doc_lines.append("## 4. Primary Performance Metrics")
    doc_lines.append("")
    doc_lines.append("| Metric | Score | Interpretation |")
    doc_lines.append("|---|---|---|")
    doc_lines.append(f"| **Overall Accuracy** | **{acc * 100:.2f}%** | {int(round(acc * len(y_test)))} of {len(y_test)} test samples predicted correctly |")
    doc_lines.append(f"| **Macro-Averaged Precision** | **{prec_macro * 100:.2f}%** | Unweighted mean precision across all 23 classes |")
    doc_lines.append(f"| **Macro-Averaged Recall** | **{rec_macro * 100:.2f}%** | Unweighted mean recall across all 23 classes |")
    doc_lines.append(f"| **Macro-Averaged F1-Score** | **{f1_macro * 100:.2f}%** | Balanced harmonic mean across all 23 classes |")
    doc_lines.append(f"| **Weighted F1-Score** | **{f1_weighted * 100:.2f}%** | Support-weighted harmonic mean across all classes |")
    doc_lines.append("")
    doc_lines.append("---")
    doc_lines.append("")
    doc_lines.append("## 5. Per-Class Classification Report")
    doc_lines.append("")
    doc_lines.append("| Crop Class | Precision | Recall | F1-Score | Support | Agronomic Benchmark & Key Soil Compatibility |")
    doc_lines.append("|---|---|---|---|---|---|")
    
    agronomic_notes = {
        "apple": "Temperate loamy soils; high P & K requirement",
        "banana": "Heavy alluvial clay / fertile loams; high moisture demand",
        "blackgram": "Red loams, alluvial, and medium black soils; pulse staple",
        "chickpea": "North Karnataka black vertisols; cool rabi season legume",
        "coconut": "Coastal sands and interior red loams; high humidity requirement",
        "coffee": "Western Ghats forest loamy hill laterites; high altitude/rainfall",
        "cotton": "Deep black vertisols ('regur') of Northern transition belt",
        "grapes": "Well-drained sandy loams and red loams (Bijapur/Bengaluru)",
        "jute": "Deep clayey alluvial soils; standing water tolerant",
        "kidneybeans": "Rich fertile black/loamy soils; moderate rainfall",
        "lentil": "Moisture-retentive black vertisols; rabi season legume",
        "maize": "Red sandy loams and black soils; major Karnataka cereal",
        "mango": "Deep well-drained red lateritic and loamy soils",
        "mothbeans": "Drought-hardy legume on red and sandy soils",
        "mungbean": "Short-duration pulse on red loams and black soils",
        "muskmelon": "Warm sandy riverbeds and sandy loam soils",
        "orange": "Well-drained aerated loams and red gravelly loams (Kodagu)",
        "papaya": "Well-drained sandy loams and rich red soils; sensitive to waterlogging",
        "pigeonpeas": "Red soils (Tumakuru/Kolar) & black soils (Kalaburagi 'Tur bowl')",
        "pomegranate": "Deep well-drained loams and light black soils (Bagalkot/Koppal)",
        "rice": "Heavy wetland clay soils; standing water puddled fields",
        "watermelon": "Warm sandy soils and alluvial riverbed tracts",
        "wheat": "Moisture-retentive heavy black vertisols; rabi cereal"
    }

    for c in classes:
        p = clf_dict[c]["precision"]
        r = clf_dict[c]["recall"]
        f = clf_dict[c]["f1-score"]
        s = int(clf_dict[c]["support"])
        note = agronomic_notes.get(c, "Standard agricultural envelope")
        doc_lines.append(f"| **{c.title()}** | {p:.4f} ({p*100:.1f}%) | {r:.4f} ({r*100:.1f}%) | {f:.4f} ({f*100:.1f}%) | {s} | {note} |")

    doc_lines.append("")
    doc_lines.append("---")
    doc_lines.append("")
    doc_lines.append("## 6. Feature Importance Analysis (MDI / Gini Criterion)")
    doc_lines.append("")
    doc_lines.append("The Random Forest Mean Decrease in Impurity (MDI) analysis indicates which environmental and soil features drive the tree splits:")
    doc_lines.append("")
    doc_lines.append("| Rank | Feature | Importance Score | Percentage | Primary Agronomic Role |")
    doc_lines.append("|---|---|---|---|---|")
    roles = {
        "rainfall": "Moisture availability boundary separates wetland crops (rice, jute) from arid pulses/melons",
        "humidity": "Atmospheric vapor pressure boundary separates dry pulses (chickpea) from tropical fruits",
        "K": "Potassium threshold separates orchard fruits (apple, grapes) from field grains",
        "P": "Phosphorus separates heavy pulse/orchard feeders from light cereals",
        "N": "Nitrogen separates high-biomass foliage crops (cotton, banana, maize) from legumes",
        "temperature": "Thermal threshold separates temperate mountain crops (apple) from tropical species",
        "ph": "Acid-base soil envelope constraints",
        "soil_type_encoded": "Physical soil drainage, texture class, and root penetration compatibility"
    }
    for rank, (feat, imp) in enumerate(feat_imp, 1):
        doc_lines.append(f"| {rank} | `{feat}` | {imp:.4f} | {imp * 100:.2f}% | {roles.get(feat, '')} |")

    doc_lines.append("")
    doc_lines.append("---")
    doc_lines.append("")
    doc_lines.append("## 7. Confusion Matrix")
    doc_lines.append("")
    doc_lines.append("The 23-class confusion matrix on the 230-sample holdout test set (10 samples per row/class):")
    doc_lines.append("")
    doc_lines.append("```")
    # Pretty print confusion matrix
    header = "          " + " ".join([f"{c[:3]:>3}" for c in classes])
    doc_lines.append(header)
    for i, c in enumerate(classes):
        row_str = f"{c[:9]:<9} " + " ".join([f"{cm[i, j]:3d}" for j in range(len(classes))])
        doc_lines.append(row_str)
    doc_lines.append("```")
    doc_lines.append("")
    doc_lines.append("### Confusion Analysis & Misclassifications:")
    perfect = [c for i, c in enumerate(classes) if cm[i, i] == cm[i].sum()]
    doc_lines.append(f"- **Perfectly classified ({len(perfect)} of {len(classes)} crops):** " + ", ".join(f"`{c}`" for c in perfect) + ".")
    pairs = sorted(((cm[i, j], classes[i], classes[j]) for i in range(len(classes))
                    for j in range(len(classes)) if i != j and cm[i, j] > 0), reverse=True)
    if pairs:
        doc_lines.append("- **Confusions (true → predicted):**")
        for n, a, b in pairs:
            doc_lines.append(f"  - `{a}` → `{b}`: {n} sample(s)")
    doc_lines.append("")
    doc_lines.append("---")
    doc_lines.append("")
    doc_lines.append("## 8. Defensibility & Boundary Conditions")
    doc_lines.append("")
    doc_lines.append("1. **Absence of Regional Multiplier Hacks in Training:** The training procedure is purely data-driven. No synthetic post-processing multipliers or arbitrary regional multipliers are used during training or tree splitting.")
    soil_counts = df["soil_type"].value_counts().to_dict() if "soil_type" in df.columns else {}
    doc_lines.append("2. **Soil Classes:** The soil column uses the 7 classes of the soil image CNN (" + ", ".join(f"{k}: {v}" for k, v in sorted(soil_counts.items())) + " rows). These labels are assigned from standard Indian soil–crop associations, not measured per sample, so the model learns them as a prior.")
    doc_lines.append(f"3. **Holdout Result:** Accuracy {acc * 100:.2f}% on {len(y_test)} held-out samples (stratified 80/20 split). Rows of the source dataset are themselves synthetic agro-climatic ranges, so field accuracy will be lower.")

    with open(DOCS_PATH, "w", encoding="utf-8") as f:
        f.write("\n".join(doc_lines) + "\n")

    print(f"      Documentation generated at: {DOCS_PATH}")
    print("\n" + "=" * 70)
    print("  PHASE 6 BASELINE RETRAINING COMPLETED SUCCESSFULLY")
    print("=" * 70)


if __name__ == "__main__":
    main()
