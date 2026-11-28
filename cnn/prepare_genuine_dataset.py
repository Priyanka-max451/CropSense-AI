"""
prepare_genuine_dataset.py
--------------------------
Builds the soil image dataset for the 7 Indian soil classes from the
"Original Dataset" (real photographs, NOT the CycleGAN-generated CyAUG set) of:

    Phantom-fs/Soil-Classification-Dataset  (https://github.com/Phantom-fs/Soil-Classification-Dataset)
    License: CC BY-NC 4.0 (non-commercial use, attribution required)
    Sheth, Mathur, Gupta, Chaurasia (2025), Engineering Applications of
    Artificial Intelligence. https://doi.org/10.1016/j.engappai.2025.111425

Steps
  1. Download every image of every class into cnn/dataset/raw/<class>/ (cached, resumable).
  2. Drop unreadable / tiny images.
  3. Remove exact duplicates (MD5) and near-duplicates (64-bit difference hash,
     Hamming distance <= NEAR_DUP_BITS). Web-scraped photos are often re-posted
     resized or re-compressed; leaving them in would leak test images into training.
     Images that occur under two different classes are dropped entirely (ambiguous label).
  4. Stratified, seeded split into train / val / test (70 / 15 / 15).
  5. Write cnn/dataset/{train,val,test}/<class>/*.jpg (shorter side <= 448 px)
     and cnn/dataset/manifest.csv.
  6. Re-create the synthetic non-soil images in cnn/dataset/test_non_soil/.

Run from project root:
    python cnn/prepare_genuine_dataset.py
"""
import csv, hashlib, io, os, random, shutil, sys
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
import httpx
from PIL import Image, ImageDraw

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATASET_DIR = os.path.join(ROOT_DIR, "cnn", "dataset")
RAW_DIR = os.path.join(DATASET_DIR, "raw")
NON_SOIL_DIR = os.path.join(DATASET_DIR, "test_non_soil")
MANIFEST = os.path.join(DATASET_DIR, "manifest.csv")

REPO = "Phantom-fs/Soil-Classification-Dataset"
BRANCH = "main"
SRC_ROOT = "Orignal-Dataset"          # (sic) folder name in the source repo

# project class name -> source folder
CLASSES = {
    "alluvial": "Alluvial_Soil",
    "arid":     "Arid_Soil",
    "black":    "Black_Soil",
    "laterite": "Laterite_Soil",
    "mountain": "Mountain_Soil",
    "red":      "Red_Soil",
    "yellow":   "Yellow_Soil",
}
SPLITS = {"train": 0.70, "val": 0.15, "test": 0.15}
SEED = 42
MIN_SIDE = 64
NEAR_DUP_BITS = 4
MAX_SHORT_SIDE = 448   # model input is a 224x224 centre crop; 2x headroom keeps the repo small
IMG_EXTS = (".jpg", ".jpeg", ".png", ".webp")
HEADERS = {"User-Agent": "soil-dataset-builder/1.0"}


# ── 1. Download ───────────────────────────────────────────────────────────────
def download_raw():
    print("=" * 60)
    print(f"  Downloading {REPO}/{SRC_ROOT} (7 classes)")
    print("=" * 60)
    tree = httpx.get(f"https://api.github.com/repos/{REPO}/git/trees/{BRANCH}?recursive=1",
                     headers=HEADERS, timeout=30).json()
    if tree.get("truncated"):
        print("  WARNING: GitHub tree listing is truncated; some images may be missing.")
    paths = [x["path"] for x in tree["tree"]
             if x["type"] == "blob" and x["path"].startswith(SRC_ROOT + "/")
             and x["path"].lower().endswith(IMG_EXTS)]
    folder_to_cls = {v: k for k, v in CLASSES.items()}
    with httpx.Client(headers=HEADERS, timeout=30, follow_redirects=True) as client:
        for cls, folder in CLASSES.items():
            out = os.path.join(RAW_DIR, cls)
            os.makedirs(out, exist_ok=True)
            items = [p for p in paths if p.split("/")[1] == folder]
            got = 0
            for p in items:
                dest = os.path.join(out, p.split("/")[-1])
                if os.path.exists(dest):
                    got += 1
                    continue
                url = f"https://raw.githubusercontent.com/{REPO}/{BRANCH}/{p}"
                for _ in range(3):
                    try:
                        r = client.get(url)
                        if r.status_code == 200:
                            with open(dest, "wb") as f:
                                f.write(r.content)
                            got += 1
                            break
                    except httpx.HTTPError:
                        pass
            print(f"  {cls:9}: {got}/{len(items)} files")
    assert set(folder_to_cls) == set(CLASSES.values())


# ── 2–3. Validate + deduplicate ───────────────────────────────────────────────
def _dhash(img: Image.Image) -> int:
    g = img.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    px = list(g.getdata())
    bits = 0
    for row in range(8):
        for col in range(8):
            bits = (bits << 1) | (px[row * 9 + col] > px[row * 9 + col + 1])
    return bits


def collect_clean():
    records, dropped = [], {"unreadable": 0, "tiny": 0, "exact_dup": 0, "near_dup": 0, "cross_class": 0}
    for cls in CLASSES:
        d = os.path.join(RAW_DIR, cls)
        for name in sorted(os.listdir(d)):
            path = os.path.join(d, name)
            try:
                with open(path, "rb") as f:
                    data = f.read()
                img = Image.open(io.BytesIO(data))
                img.load()
                img = img.convert("RGB")
            except Exception:
                dropped["unreadable"] += 1
                continue
            if min(img.size) < MIN_SIDE:
                dropped["tiny"] += 1
                continue
            records.append({"cls": cls, "src": name, "path": path, "img": img,
                            "md5": hashlib.md5(data).hexdigest(), "dhash": _dhash(img),
                            "pixels": img.size[0] * img.size[1]})

    # Group near-identical images (union-find over pairs within NEAR_DUP_BITS).
    parent = list(range(len(records)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(records)):
        for j in range(i + 1, len(records)):
            a, b = records[i], records[j]
            if a["md5"] == b["md5"] or bin(a["dhash"] ^ b["dhash"]).count("1") <= NEAR_DUP_BITS:
                parent[find(i)] = find(j)

    groups = {}
    for i, r in enumerate(records):
        groups.setdefault(find(i), []).append(r)

    kept = []
    for g in groups.values():
        if len({r["cls"] for r in g}) > 1:          # same photo labelled as two soil types
            dropped["cross_class"] += len(g)
            continue
        best = max(g, key=lambda r: r["pixels"])      # keep the highest-resolution copy
        kept.append(best)
        for r in g:
            if r is not best:
                dropped["exact_dup" if r["md5"] == best["md5"] else "near_dup"] += 1
    return kept, dropped


# ── 4–5. Split + write ────────────────────────────────────────────────────────
def split_and_write(kept):
    for s in SPLITS:
        shutil.rmtree(os.path.join(DATASET_DIR, s), ignore_errors=True)
    rng = random.Random(SEED)
    rows = []
    print("\n  class      train  val  test  total")
    for cls in CLASSES:
        items = sorted([r for r in kept if r["cls"] == cls], key=lambda r: r["src"])
        rng.shuffle(items)
        n = len(items)
        n_val = max(1, round(n * SPLITS["val"]))
        n_test = max(1, round(n * SPLITS["test"]))
        parts = {"test": items[:n_test], "val": items[n_test:n_test + n_val], "train": items[n_test + n_val:]}
        for split, its in parts.items():
            out = os.path.join(DATASET_DIR, split, cls)
            os.makedirs(out, exist_ok=True)
            for k, r in enumerate(its):
                fname = f"{cls}_{k:04d}.jpg"
                img = r["img"]
                if min(img.size) > MAX_SHORT_SIDE:
                    f = MAX_SHORT_SIDE / min(img.size)
                    img = img.resize((round(img.size[0] * f), round(img.size[1] * f)), Image.Resampling.LANCZOS)
                img.save(os.path.join(out, fname), "JPEG", quality=92)
                rows.append({"split": split, "class": cls, "file": f"{split}/{cls}/{fname}",
                             "source": f"{SRC_ROOT}/{CLASSES[cls]}/{r['src']}", "md5": r["md5"]})
        print(f"  {cls:9} {len(parts['train']):5d} {len(parts['val']):4d} {len(parts['test']):5d} {n:6d}")
    with open(MANIFEST, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["split", "class", "file", "source", "md5"])
        w.writeheader()
        w.writerows(rows)
    print(f"\n  Manifest -> {MANIFEST}")


# ── 6. Non-soil images (out-of-domain rejection tests) ────────────────────────
def create_non_soil_images():
    os.makedirs(NON_SOIL_DIR, exist_ok=True)
    im = Image.new("RGB", (224, 224), (20, 180, 45))
    ImageDraw.Draw(im).polygon([(20, 20), (200, 100), (50, 200)], fill=(10, 220, 60))
    im.save(os.path.join(NON_SOIL_DIR, "non_soil_foliage_green.jpg"), "JPEG")
    im = Image.new("RGB", (224, 224), (30, 120, 240))
    ImageDraw.Draw(im).ellipse([40, 40, 180, 180], fill=(70, 160, 255))
    im.save(os.path.join(NON_SOIL_DIR, "non_soil_blue_sky.jpg"), "JPEG")
    Image.new("RGB", (224, 224), (250, 10, 15)).save(os.path.join(NON_SOIL_DIR, "non_soil_solid_red_graphic.jpg"), "JPEG")
    im = Image.new("RGB", (224, 224), (245, 245, 245))
    d = ImageDraw.Draw(im)
    for y in range(30, 200, 20):
        d.line([(25, y), (195, y)], fill=(30, 30, 30), width=3)
    im.save(os.path.join(NON_SOIL_DIR, "non_soil_document_text.jpg"), "JPEG")
    im = Image.new("RGB", (224, 224), (180, 180, 190))
    d = ImageDraw.Draw(im)
    for i in range(0, 224, 25):
        d.line([(i, 0), (i, 224)], fill=(120, 120, 130), width=2)
        d.line([(0, i), (224, i)], fill=(120, 120, 130), width=2)
    im.save(os.path.join(NON_SOIL_DIR, "non_soil_metal_grid.jpg"), "JPEG")


if __name__ == "__main__":
    download_raw()
    kept, dropped = collect_clean()
    print(f"\n  Kept {len(kept)} unique images. Dropped: {dropped}")
    split_and_write(kept)
    create_non_soil_images()
    print("\nDataset preparation completed.")
