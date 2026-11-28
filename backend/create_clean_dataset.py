"""
create_clean_dataset.py
───────────────────────
Builds the crop recommendation training dataset with a soil-type column that
matches the 7 classes predicted by the soil image CNN.

1. Loads datasets/Crop_recommendation.csv (1150 rows, 23 crops, 50 rows each).
   Features: N, P, K, temperature, humidity, ph, rainfall.
2. Adds 'soil_type' (alluvial, arid, black, laterite, mountain, red, yellow)
   and 'soil_type_encoded' (alphabetical index, same order as the CNN).
3. Saves datasets/Crop_recommendation_clean.csv.

IMPORTANT — the soil column is ASSIGNED, not measured.
The source dataset has no soil information. Each crop's 50 rows are split
across the soil types the crop is conventionally grown on in India, following
the standard soil–crop associations (NCERT "Resources and Development";
ICAR crop production guides), e.g. cotton on black (regur) soil, jute on
alluvial soil, coffee on laterite soil, apple on mountain soil, moth bean on
arid soil. The model therefore learns these associations as a prior; it does
not discover them from field data. State this when reporting results.
"""
import os
import numpy as np
import pandas as pd

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(BASE_DIR)
INPUT_PATH = os.path.join(ROOT_DIR, "datasets", "Crop_recommendation.csv")
OUTPUT_PATH = os.path.join(ROOT_DIR, "datasets", "Crop_recommendation_clean.csv")

# Alphabetical order == cnn/train_cnn.py SOIL_CLASSES order.
SOIL_CLASSES = ["alluvial", "arid", "black", "laterite", "mountain", "red", "yellow"]
SOIL_TYPE_MAPPING = {s: i for i, s in enumerate(SOIL_CLASSES)}

# Rows per soil type for each crop (each crop has 50 rows).
AGRONOMIC_SOIL_DISTRIBUTION = {
    # cereals
    "rice":        {"alluvial": 25, "yellow": 12, "laterite": 8, "red": 5},
    "wheat":       {"alluvial": 35, "black": 15},
    "maize":       {"alluvial": 15, "red": 15, "yellow": 10, "black": 5, "mountain": 5},
    # pulses
    "chickpea":    {"black": 30, "alluvial": 15, "red": 5},
    "kidneybeans": {"mountain": 25, "alluvial": 15, "red": 10},
    "pigeonpeas":  {"red": 20, "black": 20, "yellow": 10},
    "mothbeans":   {"arid": 40, "red": 10},
    "mungbean":    {"red": 15, "alluvial": 15, "arid": 10, "black": 10},
    "blackgram":   {"red": 15, "alluvial": 15, "black": 10, "yellow": 10},
    "lentil":      {"alluvial": 35, "black": 15},
    # fibre / plantation
    "cotton":      {"black": 35, "red": 10, "alluvial": 5},
    "jute":        {"alluvial": 50},
    "coffee":      {"laterite": 25, "red": 15, "mountain": 10},
    "coconut":     {"laterite": 25, "alluvial": 15, "red": 10},
    # fruits
    "pomegranate": {"black": 25, "red": 15, "arid": 10},
    "banana":      {"alluvial": 30, "laterite": 10, "black": 10},
    "mango":       {"red": 20, "laterite": 20, "alluvial": 10},
    "grapes":      {"black": 30, "red": 20},
    "watermelon":  {"arid": 25, "alluvial": 25},
    "muskmelon":   {"arid": 25, "alluvial": 25},
    "apple":       {"mountain": 50},
    "orange":      {"black": 20, "mountain": 20, "red": 10},
    "papaya":      {"alluvial": 20, "red": 20, "laterite": 10},
}


def build_clean_dataset():
    df = pd.read_csv(INPUT_PATH)
    print(f"Loaded {len(df)} rows from {INPUT_PATH}")

    missing = set(df["label"].unique()) - set(AGRONOMIC_SOIL_DISTRIBUTION)
    if missing:
        raise ValueError(f"No soil distribution defined for crops: {sorted(missing)}")

    df["soil_type"] = None
    for crop, dist in AGRONOMIC_SOIL_DISTRIBUTION.items():
        idx = df.index[df["label"] == crop]
        if len(idx) == 0:
            continue
        soils = [s for s, n in dist.items() for _ in range(n)]
        if len(soils) != len(idx):
            raise ValueError(f"{crop}: distribution sums to {len(soils)} but dataset has {len(idx)} rows")
        bad = set(dist) - set(SOIL_CLASSES)
        if bad:
            raise ValueError(f"{crop}: unknown soil types {bad}")
        np.random.RandomState(42).shuffle(soils)
        df.loc[idx, "soil_type"] = soils

    df["soil_type_encoded"] = df["soil_type"].map(SOIL_TYPE_MAPPING).astype(int)

    print("\nSoil type distribution:")
    print(df["soil_type"].value_counts().reindex(SOIL_CLASSES).to_string())

    cols = ["N", "P", "K", "temperature", "humidity", "ph", "rainfall", "soil_type", "soil_type_encoded", "label"]
    df = df[cols]
    df.to_csv(OUTPUT_PATH, index=False)
    print(f"\nSaved clean dataset ({len(df)} rows) to: {OUTPUT_PATH}")
    return df


if __name__ == "__main__":
    build_clean_dataset()
