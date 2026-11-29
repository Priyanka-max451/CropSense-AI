"""
history.py — prediction history in SQLite (data/cropsense.db by default).

Why SQLite: durable across restarts, safe with several threads/processes (WAL mode,
transactions), no extra server to run. For multi-instance cloud deployments point
CROPSENSE_DB_PATH at a persistent volume (see docs/DEPLOYMENT_GUIDE.md).

Schema (version 1)
    predictions(id TEXT PRIMARY KEY, timestamp TEXT, location TEXT, soil_type TEXT,
                top_crop TEXT, crop_names TEXT, record TEXT /* full JSON */)
    meta(key TEXT PRIMARY KEY, value TEXT)          -- schema_version, legacy_import

Migration: on first start, records from the legacy JSON file (data/predictions_history.json)
are imported unchanged (IDs kept). The JSON file is then renamed to
predictions_history.migrated-<timestamp>.json — never deleted. A corrupted legacy file is
renamed to .corrupt-<timestamp>.json and skipped; malformed records are skipped and counted.

Privacy: records contain coordinates. In non-development environments the API
requires the configured single-administrator session for history access. Records
remain in one shared administrator history; this is not per-user storage.
"""
import json
import logging
import os
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Dict, List, Optional

log = logging.getLogger("cropsense.history")

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.environ.get("CROPSENSE_DB_PATH", os.path.join(ROOT_DIR, "data", "cropsense.db"))
LEGACY_JSON = os.environ.get("CROPSENSE_LEGACY_HISTORY", os.path.join(ROOT_DIR, "data", "predictions_history.json"))
MAX_RECORDS = int(os.environ.get("CROPSENSE_HISTORY_MAX", "5000"))
SCHEMA_VERSION = "1"

_init_lock = threading.Lock()
_initialised_for: Optional[str] = None


@contextmanager
def _connect():
    _ensure_schema()
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        with conn:                      # one transaction; commit or roll back
            yield conn
    finally:
        conn.close()


def _ensure_schema():
    global _initialised_for
    if _initialised_for == DB_PATH:
        return
    with _init_lock:
        if _initialised_for == DB_PATH:
            return
        os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
        conn = sqlite3.connect(DB_PATH, timeout=10)
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            with conn:
                conn.execute("""CREATE TABLE IF NOT EXISTS predictions (
                    id TEXT PRIMARY KEY, timestamp TEXT NOT NULL, location TEXT, soil_type TEXT,
                    top_crop TEXT, crop_names TEXT, record TEXT NOT NULL)""")
                conn.execute("CREATE INDEX IF NOT EXISTS ix_pred_ts ON predictions(timestamp)")
                conn.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)")
                conn.execute("INSERT OR IGNORE INTO meta VALUES ('schema_version', ?)", (SCHEMA_VERSION,))
            _import_legacy_json(conn)
        finally:
            conn.close()
        _initialised_for = DB_PATH


def _import_legacy_json(conn):
    if not os.path.exists(LEGACY_JSON):
        return
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    try:
        with open(LEGACY_JSON, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, list):
            raise ValueError("history root is not a list")
    except (ValueError, OSError) as e:
        target = LEGACY_JSON.replace(".json", f".corrupt-{stamp}.json")
        os.replace(LEGACY_JSON, target)
        log.error("Legacy history unreadable (%s); moved to %s, not imported", e, target)
        return
    imported = skipped = 0
    with conn:
        for rec in data:
            if not isinstance(rec, dict) or not rec.get("id"):
                skipped += 1
                continue
            rec.setdefault("timestamp", rec["id"])
            _insert(conn, rec, ignore_existing=True)
            imported += 1
        conn.execute("INSERT OR REPLACE INTO meta VALUES ('legacy_import', ?)",
                     (json.dumps({"at": stamp, "imported": imported, "skipped": skipped}),))
    os.replace(LEGACY_JSON, LEGACY_JSON.replace(".json", f".migrated-{stamp}.json"))
    log.info("Imported %d legacy history records (%d malformed skipped)", imported, skipped)


def _crop_names(rec) -> List[str]:
    return [str(c.get("name", "")).lower() for c in (rec.get("crops") or []) if isinstance(c, dict)]


def _insert(conn, rec: Dict, ignore_existing=False):
    names = _crop_names(rec)
    conn.execute(
        f"INSERT {'OR IGNORE' if ignore_existing else ''} INTO predictions "
        "(id, timestamp, location, soil_type, top_crop, crop_names, record) VALUES (?,?,?,?,?,?,?)",
        (str(rec["id"]), str(rec.get("timestamp", "")), str(rec.get("location") or ""),
         str(rec.get("soil_type") or ""), names[0] if names else "", "|" + "|".join(names) + "|",
         json.dumps(rec, ensure_ascii=False)))


def _row_to_record(row) -> Optional[Dict]:
    try:
        rec = json.loads(row["record"])
        return rec if isinstance(rec, dict) else None
    except (ValueError, TypeError):
        log.warning("Skipping unreadable history row %s", row["id"])
        return None


HISTORY_FIELDS = (
    "location", "latitude", "longitude", "soil_type", "soil_confidence", "soil_alternatives",
    "temperature", "humidity", "rainfall", "rainfall_definition", "ph", "ph_source", "organic_carbon",
    "N", "P", "K", "npk_unit", "npk_district", "npk_reference_place", "npk_distance_km", "npk_source_type",
    "npk_is_measured", "npk_source_note", "weather_source", "rainfall_source", "weather_retrieved_at",
    "npk_out_of_training_range", "all_ood_features", "ood_warning", "warnings", "recommendation_status",
)


def save_prediction(result: Dict = None, image_name: str = "soil_image", **legacy) -> Dict:
    """Save a prediction (the full API result dict). Returns the stored record."""
    src = dict(result or {}, **legacy)
    record = {"id": str(uuid.uuid4()), "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    for k in HISTORY_FIELDS:
        if k in src:
            record[k] = src[k]
    crops = src.get("crops") or src.get("unvalidated_crops") or []
    record["crops"] = [{k: c.get(k) for k in ("name", "confidence", "confidence_level", "season", "water_need")}
                       for c in crops if isinstance(c, dict)]
    record["crops_withheld"] = bool(not src.get("crops") and src.get("unvalidated_crops"))
    record["image_name"] = os.path.basename(str(image_name or "soil_image"))[:120]
    with _connect() as conn:
        _insert(conn, record)
        conn.execute("DELETE FROM predictions WHERE id NOT IN "
                     "(SELECT id FROM predictions ORDER BY timestamp DESC LIMIT ?)", (MAX_RECORDS,))
    return record


_SORTS = {"date_desc": "timestamp DESC, rowid DESC", "date_asc": "timestamp ASC, rowid ASC",
          "crop": "top_crop ASC, timestamp ASC"}


def get_history(limit: int = 50, soil_type_filter: Optional[str] = None, search: Optional[str] = None,
                crop: Optional[str] = None, sort: str = "date_desc") -> List[Dict]:
    where, args = [], []
    if soil_type_filter:
        where.append("lower(soil_type) = ?"); args.append(soil_type_filter.lower())
    if crop:
        where.append("crop_names LIKE ?"); args.append(f"%|{crop.lower()}|%")
    if search:
        where.append("lower(location) LIKE ?"); args.append(f"%{search.lower()}%")
    sql = ("SELECT id, record FROM predictions" + (" WHERE " + " AND ".join(where) if where else "")
           + f" ORDER BY {_SORTS.get(sort, _SORTS['date_desc'])} LIMIT ?")
    with _connect() as conn:
        rows = conn.execute(sql, (*args, max(0, int(limit)))).fetchall()
    return [r for r in (_row_to_record(x) for x in rows) if r]


def get_prediction_by_id(prediction_id: str) -> Optional[Dict]:
    with _connect() as conn:
        row = conn.execute("SELECT id, record FROM predictions WHERE id = ?", (prediction_id,)).fetchone()
    return _row_to_record(row) if row else None


def delete_prediction(prediction_id: str) -> bool:
    with _connect() as conn:
        return conn.execute("DELETE FROM predictions WHERE id = ?", (prediction_id,)).rowcount > 0


def clear_history() -> int:
    with _connect() as conn:
        return conn.execute("DELETE FROM predictions").rowcount


def get_soil_types() -> List[str]:
    with _connect() as conn:
        return [r[0] for r in conn.execute(
            "SELECT DISTINCT soil_type FROM predictions WHERE soil_type != '' ORDER BY soil_type")]


def get_stats() -> Dict:
    with _connect() as conn:
        total = conn.execute("SELECT COUNT(*) FROM predictions").fetchone()[0]
        locs = conn.execute("SELECT COUNT(DISTINCT location) FROM predictions WHERE location != ''").fetchone()[0]
        soils = conn.execute("SELECT COUNT(DISTINCT soil_type) FROM predictions WHERE soil_type != ''").fetchone()[0]
        top = conn.execute("SELECT top_crop, COUNT(*) n FROM predictions WHERE top_crop != '' "
                           "GROUP BY top_crop ORDER BY n DESC LIMIT 10").fetchall()
        confs = []
        for (rec,) in conn.execute("SELECT record FROM predictions"):
            try:
                c = json.loads(rec).get("soil_confidence")
                if isinstance(c, (int, float)):
                    confs.append(c)
            except (ValueError, AttributeError):
                pass
    return {"total_predictions": total, "unique_locations": locs, "unique_soil_types": soils,
            "avg_soil_confidence": round(sum(confs) / len(confs), 3) if confs else 0.0,
            "top_crops": {r[0].title(): r[1] for r in top}}


def health() -> Dict:
    try:
        with _connect() as conn:
            n = conn.execute("SELECT COUNT(*) FROM predictions").fetchone()[0]
            ver = conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0]
        return {"ok": True, "records": n, "schema_version": ver, "engine": "sqlite"}
    except Exception as e:
        return {"ok": False, "error": type(e).__name__, "engine": "sqlite"}
