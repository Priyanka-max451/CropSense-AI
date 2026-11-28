"""utils.py — shared helpers and crop reference metadata for the backend.

Crop metadata policy (no invented numbers):
  • season / water_need — general agronomic guidance for India, not location-specific.
  • msp — Government of India Minimum Support Price (a procurement floor price,
    NOT a market price), with the marketing season and source it applies to.
    Only crops that have an MSP get one; everything else is None.
  • yield — None: no verified, citable yield source is bundled with the project.
    The UI shows "Not available" instead of a made-up range.
Verify MSP values against the latest CACP / PIB notification before relying on them.
"""
import os

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def root_path(*parts) -> str:
    """Return absolute path relative to the project root."""
    return os.path.join(ROOT_DIR, *parts)


def ensure_dirs():
    for d in ["models", "datasets"]:
        os.makedirs(root_path(d), exist_ok=True)


_KHARIF_2024 = ("Kharif Marketing Season 2024-25",
                "Govt. of India, CCEA decision on MSP for Kharif crops (PIB, 19 Jun 2024)")
_RABI_2025 = ("Rabi Marketing Season 2025-26",
              "Govt. of India, CCEA decision on MSP for Rabi crops (PIB, 16 Oct 2024)")
_JUTE_2024 = ("Jute season 2024-25", "Govt. of India, CCEA decision on MSP for raw jute (PIB, Mar 2024)")
_COPRA_2024 = ("Copra season 2024", "Govt. of India, CCEA decision on MSP for copra (PIB, Dec 2023)")


def _msp(value, commodity, period):
    season, source = period
    return {"value": value, "unit": "₹/quintal", "commodity": commodity,
            "season": season, "source": source, "kind": "Minimum Support Price (floor price, not market price)"}


# season, water_need: general guidance. msp: see module docstring.
CROP_INFO: dict = {
    "rice":        {"season": "Kharif", "water_need": "High",   "msp": _msp(2300, "Paddy (Common)", _KHARIF_2024)},
    "wheat":       {"season": "Rabi",   "water_need": "Medium", "msp": _msp(2425, "Wheat", _RABI_2025)},
    "maize":       {"season": "Kharif", "water_need": "Medium", "msp": _msp(2225, "Maize", _KHARIF_2024)},
    "chickpea":    {"season": "Rabi",   "water_need": "Low",    "msp": _msp(5650, "Gram", _RABI_2025)},
    "kidneybeans": {"season": "Kharif", "water_need": "Medium", "msp": None},
    "pigeonpeas":  {"season": "Kharif", "water_need": "Low",    "msp": _msp(7550, "Tur (Arhar)", _KHARIF_2024)},
    "mothbeans":   {"season": "Kharif", "water_need": "Low",    "msp": None},
    "mungbean":    {"season": "Kharif", "water_need": "Low",    "msp": _msp(8682, "Moong", _KHARIF_2024)},
    "blackgram":   {"season": "Kharif", "water_need": "Low",    "msp": _msp(7400, "Urad", _KHARIF_2024)},
    "lentil":      {"season": "Rabi",   "water_need": "Low",    "msp": _msp(6700, "Lentil (Masur)", _RABI_2025)},
    "cotton":      {"season": "Kharif", "water_need": "Medium", "msp": _msp(7121, "Cotton (Medium Staple)", _KHARIF_2024)},
    "jute":        {"season": "Kharif", "water_need": "High",   "msp": _msp(5335, "Raw Jute (TD-3)", _JUTE_2024)},
    "coconut":     {"season": "Annual", "water_need": "High",   "msp": _msp(11160, "Copra (Milling)", _COPRA_2024)},
    "coffee":      {"season": "Annual", "water_need": "Medium", "msp": None},
    "pomegranate": {"season": "Annual", "water_need": "Low",    "msp": None},
    "banana":      {"season": "Annual", "water_need": "High",   "msp": None},
    "mango":       {"season": "Summer", "water_need": "Medium", "msp": None},
    "grapes":      {"season": "Annual", "water_need": "Medium", "msp": None},
    "watermelon":  {"season": "Summer", "water_need": "High",   "msp": None},
    "muskmelon":   {"season": "Summer", "water_need": "Medium", "msp": None},
    "apple":       {"season": "Annual", "water_need": "Medium", "msp": None},
    "orange":      {"season": "Annual", "water_need": "Medium", "msp": None},
    "papaya":      {"season": "Annual", "water_need": "High",   "msp": None},
}

GUIDANCE_NOTE = "Season and water need are general guidance for India, not specific to your field."


def crop_info(name: str) -> dict:
    base = CROP_INFO.get(name.lower(), {"season": None, "water_need": None, "msp": None})
    return {**base, "yield": None, "guidance_note": GUIDANCE_NOTE}
