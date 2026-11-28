"""
evaluate_soil_pipeline.py
─────────────────────────
End-to-end evaluation of the production soil classifier exactly as the API
calls it (cnn.predict_soil.predict_soil_from_bytes): image quality checks,
CNN, colour tie-break and the confidence rejection threshold.

  • every image in cnn/dataset/test/<class>/  → accuracy, balanced accuracy,
    per-class recall, and how many genuine soil photos were wrongly rejected
  • every image in cnn/dataset/test_non_soil/ → how many were correctly rejected

Run from project root:
    python tests/evaluate_soil_pipeline.py
Writes tests/results/soil_pipeline_eval.json
"""
import json, os, sys
from collections import Counter, defaultdict

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT_DIR)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from cnn.predict_soil import predict_soil_from_bytes, InvalidSoilImage, SOIL_CLASSES  # noqa: E402

TEST_DIR = os.path.join(ROOT_DIR, "cnn", "dataset", "test")
NON_SOIL_DIR = os.path.join(ROOT_DIR, "cnn", "dataset", "test_non_soil")
OUT = os.path.join(ROOT_DIR, "tests", "results", "soil_pipeline_eval.json")


def _run(path):
    with open(path, "rb") as f:
        data = f.read()
    try:
        cls, conf = predict_soil_from_bytes(data)
        return cls, conf
    except InvalidSoilImage:
        return None, None


def main():
    per_class = defaultdict(Counter)
    confusion = defaultdict(Counter)
    for cls in SOIL_CLASSES:
        d = os.path.join(TEST_DIR, cls)
        for name in sorted(os.listdir(d)):
            pred, _ = _run(os.path.join(d, name))
            per_class[cls]["n"] += 1
            if pred is None:
                per_class[cls]["rejected"] += 1
                confusion[cls]["<rejected>"] += 1
            else:
                per_class[cls]["correct"] += int(pred == cls)
                confusion[cls][pred] += 1

    n = sum(c["n"] for c in per_class.values())
    correct = sum(c["correct"] for c in per_class.values())
    rejected = sum(c["rejected"] for c in per_class.values())
    recalls = {c: per_class[c]["correct"] / per_class[c]["n"] for c in SOIL_CLASSES}

    non_soil = {}
    for name in sorted(os.listdir(NON_SOIL_DIR)):
        pred, conf = _run(os.path.join(NON_SOIL_DIR, name))
        non_soil[name] = "rejected" if pred is None else f"ACCEPTED as {pred} ({conf:.0%})"

    print(f"Soil test images : {n}")
    print(f"Accuracy         : {correct / n:.1%}  ({correct}/{n}; rejected counted as wrong)")
    print(f"Balanced accuracy: {sum(recalls.values()) / len(recalls):.1%}")
    print(f"Wrongly rejected : {rejected}/{n} genuine soil photos")
    print("\nPer-class recall:")
    for c in SOIL_CLASSES:
        top = ", ".join(f"{k}:{v}" for k, v in confusion[c].most_common() if k != c)
        print(f"  {c:9} {recalls[c]:6.1%}  ({per_class[c]['correct']}/{per_class[c]['n']})  errors: {top or '-'}")
    print("\nNon-soil images:")
    for k, v in non_soil.items():
        print(f"  {k:32} {v}")

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as f:
        json.dump({
            "n_test": n,
            "accuracy": round(correct / n, 4),
            "balanced_accuracy": round(sum(recalls.values()) / len(recalls), 4),
            "wrongly_rejected": rejected,
            "per_class_recall": {c: round(r, 4) for c, r in recalls.items()},
            "confusion": {c: dict(confusion[c]) for c in SOIL_CLASSES},
            "non_soil": non_soil,
        }, f, indent=2)
    print(f"\nResults -> {OUT}")


if __name__ == "__main__":
    main()
