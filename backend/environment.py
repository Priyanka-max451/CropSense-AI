"""
environment.py — live environmental inputs for crop prediction.

No fabricated values: every fetch either returns real data with its source,
timestamp and definition, or returns None with the reason. The caller decides
what to do (ask the user for the value, or refuse to predict).

Weather
  • temperature (°C) and relative humidity (%), current conditions:
      1. OpenWeatherMap current weather (if OPENWEATHER_API_KEY is set)
      2. Open-Meteo current weather (free, no key) if OpenWeatherMap fails or has no key
  • rainfall (mm): ACCUMULATED PRECIPITATION OVER THE PAST 30 DAYS from Open-Meteo
    (daily precipitation_sum, past_days=30).
    The crop training dataset gives rainfall in mm without defining the period; its
    values (≈ 7–316 mm, median ≈ 94 mm) match a monthly total, not hourly rain. The
    previous implementation used OpenWeatherMap's last-1-hour rain (usually 0 mm),
    which is not comparable. The 30-day window is an assumption, documented in
    docs/KNOWN_LIMITATIONS.md.
  Three rainfall quantities are reported and never mixed up:
      rain_last_1h_mm      CURRENT   — OpenWeatherMap last-hour rain (only with an API key)   display only
      rainfall             RECENT    — past 30 days total (Open-Meteo)                        model input
      rain_forecast_7d_mm  FORECAST  — next 7 days total incl. today (Open-Meteo)             display only

Soil
  • pH (H2O) and soil organic carbon, 0–5 cm depth mean, ISRIC SoilGrids 2.0 REST API.
    SoilGrids stores pH×10 and SOC in dg/kg; values are converted to pH units and g/kg.
"""
import asyncio
import logging
import os
from datetime import datetime, timezone
from typing import Optional

import httpx

log = logging.getLogger("cropsense.environment")

OPENWEATHER_URL = "https://api.openweathermap.org/data/2.5/weather"
OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
SOILGRIDS_URL = "https://rest.isric.org/soilgrids/v2.0/properties/query"

WEATHER_TIMEOUT_S = float(os.getenv("WEATHER_TIMEOUT_S", "8"))
SOIL_TIMEOUT_S = float(os.getenv("PREDICT_SOILGRIDS_TIMEOUT_S", "12"))
RAINFALL_WINDOW_DAYS = 30
RAINFALL_DEFINITION = f"Total precipitation over the past {RAINFALL_WINDOW_DAYS} days (Open-Meteo daily precipitation_sum)"
SOIL_DEPTH = "0-5cm"
FORECAST_DAYS = 7
SOIL_CACHE_TTL_S = float(os.getenv("SOIL_CACHE_TTL_S", str(30 * 24 * 3600)))   # SoilGrids values are static
_soil_cache: dict = {}          # (lat3, lon3) -> (expires_at, result); successful lookups only
_SOIL_CACHE_MAX = 5000


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _api_key() -> Optional[str]:
    return os.getenv("OPENWEATHER_API_KEY") or os.getenv("OPENWEATHER_KEY") or None


# ── Weather ───────────────────────────────────────────────────────────────────
async def _openweather(client: httpx.AsyncClient, lat: float, lon: float) -> dict:
    key = _api_key()
    if not key:
        raise RuntimeError("OPENWEATHER_API_KEY not configured")
    r = await client.get(OPENWEATHER_URL, params={"lat": lat, "lon": lon, "appid": key, "units": "metric"})
    if r.status_code == 401:
        raise RuntimeError("OpenWeatherMap rejected the API key (HTTP 401)")
    if r.status_code == 429:
        raise RuntimeError("OpenWeatherMap rate limit reached (HTTP 429)")
    if r.status_code != 200:
        raise RuntimeError(f"OpenWeatherMap HTTP {r.status_code}")
    d = r.json()
    temp, hum = d.get("main", {}).get("temp"), d.get("main", {}).get("humidity")
    if not isinstance(temp, (int, float)) or not isinstance(hum, (int, float)):
        raise RuntimeError("OpenWeatherMap response missing temperature/humidity")
    if not (-60 <= temp <= 60 and 0 <= hum <= 100):
        raise RuntimeError(f"OpenWeatherMap returned implausible values (temp={temp}, humidity={hum})")
    rain = d.get("rain") or {}
    return {
        "temperature": float(temp),
        "humidity": float(hum),
        "rain_last_1h_mm": float(rain.get("1h", 0.0) or 0.0),
        "place_name": d.get("name") or None,
        "source": "OpenWeatherMap current weather API",
    }


async def _open_meteo(client: httpx.AsyncClient, lat: float, lon: float) -> dict:
    r = await client.get(OPEN_METEO_URL, params={
        "latitude": lat, "longitude": lon,
        "current": "temperature_2m,relative_humidity_2m,precipitation",
        "daily": "precipitation_sum",
        "past_days": RAINFALL_WINDOW_DAYS, "forecast_days": FORECAST_DAYS, "timezone": "auto",
    })
    if r.status_code != 200:
        raise RuntimeError(f"Open-Meteo HTTP {r.status_code}")
    d = r.json()
    cur = d.get("current") or {}
    daily = (d.get("daily") or {})
    days, sums = daily.get("time") or [], daily.get("precipitation_sum") or []
    today = (cur.get("time") or "")[:10]
    # Past days only (exclude today's partial/forecast value).
    past = [s for t, s in zip(days, sums) if t < today][-RAINFALL_WINDOW_DAYS:] if today else sums[:RAINFALL_WINDOW_DAYS]
    valid = [float(s) for s in past if isinstance(s, (int, float))]
    rain_total = round(sum(valid), 1) if len(valid) >= RAINFALL_WINDOW_DAYS * 0.8 else None
    future = [float(s) for t, s in zip(days, sums) if today and t >= today and isinstance(s, (int, float))][:FORECAST_DAYS]
    return {
        "rain_forecast_7d_mm": round(sum(future), 1) if len(future) == FORECAST_DAYS else None,
        "temperature": cur.get("temperature_2m"),
        "humidity": cur.get("relative_humidity_2m"),
        "rainfall_30d_mm": rain_total,
        "rainfall_days_counted": len(valid),
        "source": "Open-Meteo forecast API (ERA5/IFS-based)",
    }


async def fetch_weather(lat: float, lon: float) -> dict:
    """Returns {temperature, humidity, rainfall, *_source, retrieved_at, errors[]}. Missing values are None."""
    out = {"temperature": None, "humidity": None, "rainfall": None, "rain_last_1h_mm": None,
           "rain_forecast_7d_mm": None, "rain_forecast_definition": f"Forecast precipitation, today + next {FORECAST_DAYS - 1} days (Open-Meteo); not used by the model",
           "temperature_source": None, "rainfall_source": None, "rainfall_definition": RAINFALL_DEFINITION,
           "place_name": None, "retrieved_at": _now(), "errors": []}
    async with httpx.AsyncClient(timeout=WEATHER_TIMEOUT_S) as client:
        ow, om = await asyncio.gather(_openweather(client, lat, lon), _open_meteo(client, lat, lon),
                                      return_exceptions=True)
    if isinstance(ow, Exception):
        out["errors"].append(f"OpenWeatherMap: {_describe(ow)}")
        log.warning("OpenWeatherMap unavailable: %s", _describe(ow))
    else:
        out.update(temperature=ow["temperature"], humidity=ow["humidity"], rain_last_1h_mm=ow["rain_last_1h_mm"],
                   place_name=ow["place_name"], temperature_source=ow["source"])
    if isinstance(om, Exception):
        out["errors"].append(f"Open-Meteo: {_describe(om)}")
        log.warning("Open-Meteo unavailable: %s", _describe(om))
    else:
        if out["temperature"] is None and isinstance(om.get("temperature"), (int, float)) \
                and isinstance(om.get("humidity"), (int, float)):
            out.update(temperature=float(om["temperature"]), humidity=float(om["humidity"]),
                       temperature_source=om["source"])
        out["rain_forecast_7d_mm"] = om.get("rain_forecast_7d_mm")
        if om.get("rainfall_30d_mm") is not None:
            out.update(rainfall=om["rainfall_30d_mm"], rainfall_source=om["source"])
        else:
            out["errors"].append(f"Open-Meteo: only {om.get('rainfall_days_counted', 0)} of "
                                 f"{RAINFALL_WINDOW_DAYS} days of rainfall data available")
    return out


# ── Soil (SoilGrids) ──────────────────────────────────────────────────────────
def _layer_mean(layers: list, name: str):
    for layer in layers:
        if layer.get("name") != name:
            continue
        for depth in layer.get("depths", []):
            if depth.get("label") == SOIL_DEPTH:
                return depth.get("values", {}).get("mean")
    return None


async def fetch_soil(lat: float, lon: float, retries: int = 1) -> dict:
    """Returns {ph, organic_carbon_gkg, source, depth, retrieved_at, error, from_cache}. Missing values are None.
    Successful results are cached per ~100 m cell (SoilGrids is a static 250 m model product)."""
    import time
    key = (round(lat, 3), round(lon, 3))
    hit = _soil_cache.get(key)
    if hit and hit[0] > time.time():
        return {**hit[1], "from_cache": True}
    result = await _fetch_soil_uncached(lat, lon, retries)
    if result["ph"] is not None:
        if len(_soil_cache) >= _SOIL_CACHE_MAX:
            _soil_cache.pop(next(iter(_soil_cache)))
        _soil_cache[key] = (time.time() + SOIL_CACHE_TTL_S, result)
    return {**result, "from_cache": False}


async def _fetch_soil_uncached(lat: float, lon: float, retries: int) -> dict:
    out = {"ph": None, "organic_carbon_gkg": None, "source": None, "depth": SOIL_DEPTH,
           "retrieved_at": _now(), "error": None}
    params = [("lon", lon), ("lat", lat), ("property", "phh2o"), ("property", "soc"),
              ("depth", SOIL_DEPTH), ("value", "mean")]
    last = None
    for attempt in range(retries + 1):
        try:
            async with httpx.AsyncClient(timeout=SOIL_TIMEOUT_S) as client:
                r = await client.get(SOILGRIDS_URL, params=params)
            if r.status_code != 200:
                raise RuntimeError(f"SoilGrids HTTP {r.status_code}")
            layers = r.json().get("properties", {}).get("layers", [])
            raw_ph, raw_soc = _layer_mean(layers, "phh2o"), _layer_mean(layers, "soc")
            if raw_ph is None:
                out["error"] = ("SoilGrids has no pH estimate for this point "
                                "(urban, water or unmapped area)")
                return out
            ph = raw_ph / 10.0                       # SoilGrids d_factor 10: pH×10
            if not (3.0 <= ph <= 10.5):
                out["error"] = f"SoilGrids returned an implausible pH ({ph})"
                return out
            out.update(ph=round(ph, 2), source="ISRIC SoilGrids 2.0 REST API (modelled 250 m estimate, 0-5 cm mean)",
                       organic_carbon_gkg=round(raw_soc / 10.0, 1) if isinstance(raw_soc, (int, float)) else None)
            return out
        except Exception as e:  # network, timeout, JSON
            last = e
            if attempt < retries:
                await asyncio.sleep(1.0)
    out["error"] = f"SoilGrids unavailable: {_describe(last)}"
    log.warning(out["error"])
    return out


def _describe(e: Exception) -> str:
    if isinstance(e, httpx.TimeoutException):
        return "request timed out"
    if isinstance(e, httpx.HTTPError):
        return f"network error ({type(e).__name__})"
    return str(e) or type(e).__name__


def config_status() -> dict:
    return {"openweather_api_key_configured": bool(_api_key()),
            "open_meteo": "no key required", "soilgrids": "no key required"}
