"""
input_assessment.py — feature compatibility layer between real-world inputs and the crop model.

For every model input it records the value, unit, where it came from and how it compares
with the crop model's training data, then derives an overall recommendation status:

  supported   all inputs inside the training range
  caution     some inputs slightly outside (≤ MODERATE_RATIO of the training range width)
  qualified   at least one input clearly outside (> MODERATE_RATIO); results shown with a warning
  blocked     at least one input more than BLOCK_RATIO range-widths outside, or SEVERE_COUNT_BLOCK
              or more inputs clearly outside. The ranking is withheld by default.

Why "blocked" exists: tree ensembles (Random Forest) cannot extrapolate. Every value beyond the
largest split threshold is treated exactly like the edge of the training data, so an input far
outside the range carries no usable information for the model. The thresholds below are
engineering heuristics chosen to make that visible — they are NOT agronomic standards and are
documented as such in docs/ML_VALIDATION_REPORT.md.

Values are never changed, clipped or rescaled here.
"""
import os

MODERATE_RATIO = float(os.getenv("OOD_MODERATE_RATIO", "0.25"))
BLOCK_RATIO = float(os.getenv("OOD_BLOCK_RATIO", "1.0"))
SEVERE_COUNT_BLOCK = int(os.getenv("OOD_SEVERE_COUNT_BLOCK", "3"))

SOURCE_KINDS = {
    "user_soil_test": "Your soil test (entered by you)",
    "published_measured": "Published measurement at a reference place near you (not your field)",
    "regional_proxy": "Regional proxy: copied from another place's published profile",
    "modelled_estimate": "Modelled estimate (SoilGrids 250 m grid, not a lab test)",
    "live_observation": "Live weather data",
    "aggregated_observation": "Aggregated weather data (past 30 days)",
}

STATUS_TEXT = {
    "supported": "All inputs are within the range the model was trained on.",
    "caution": "Some inputs are slightly outside the training range. Recommendations are indicative.",
    "qualified": ("Some inputs are well outside the training range, so the model is extrapolating. "
                  "Treat the ranking as low-reliability and confirm with a soil test and local experts."),
    "blocked": ("Inputs are so far outside the training data that the model cannot tell them apart from the "
                "edge of its data. The crop ranking is withheld; get a lab soil test and consult your local "
                "agriculture officer / Krishi Vigyan Kendra."),
}


def _severity(value, lo, hi):
    if value is None:
        return "missing", None
    if lo <= value <= hi:
        return "none", 0.0
    width = max(hi - lo, 1e-9)
    ratio = ((lo - value) if value < lo else (value - hi)) / width
    if ratio > BLOCK_RATIO:
        return "extreme", ratio
    return ("severe" if ratio > MODERATE_RATIO else "moderate"), ratio


def assess_inputs(values: dict, sources: dict, ranges: dict) -> dict:
    """
    values:  {feature: number}
    sources: {feature: {"kind": key of SOURCE_KINDS, "detail": str}}
    ranges:  {feature: {"min", "max", "unit"}} — the crop model's training ranges
    """
    features = []
    for f, rng in ranges.items():
        v = values.get(f)
        sev, ratio = _severity(v, rng["min"], rng["max"])
        src = sources.get(f, {})
        features.append({
            "feature": f, "value": v, "unit": rng["unit"],
            "training_min": rng["min"], "training_max": rng["max"],
            "status": "in_range" if sev == "none" else ("missing" if sev == "missing" else "out_of_range"),
            "severity": sev,
            "distance_in_range_widths": None if ratio is None else round(ratio, 2),
            "source_kind": src.get("kind"),
            "source_label": SOURCE_KINDS.get(src.get("kind"), src.get("kind")),
            "source_detail": src.get("detail"),
        })

    severe = [x["feature"] for x in features if x["severity"] in ("severe", "extreme")]
    extreme = [x["feature"] for x in features if x["severity"] == "extreme"]
    moderate = [x["feature"] for x in features if x["severity"] == "moderate"]
    if extreme or len(severe) >= SEVERE_COUNT_BLOCK:
        status = "blocked"
    elif severe:
        status = "qualified"
    elif moderate:
        status = "caution"
    else:
        status = "supported"

    kinds = {}
    for x in features:
        kinds.setdefault(x["source_kind"] or "unknown", []).append(x["feature"])

    reason = STATUS_TEXT[status]
    if extreme:
        reason += " Far outside: " + ", ".join(
            f'{x["feature"]}={x["value"]:g} {x["unit"]} (trained on {x["training_min"]:g}–{x["training_max"]:g})'
            for x in features if x["severity"] == "extreme") + "."
    return {
        "status": status,
        "message": reason,
        "features": features,
        "out_of_range": [x["feature"] for x in features if x["status"] == "out_of_range"],
        "severe": severe,
        "extreme": extreme,
        "inputs_by_source": kinds,
        "thresholds": {"moderate_ratio": MODERATE_RATIO, "block_ratio": BLOCK_RATIO,
                       "severe_count_block": SEVERE_COUNT_BLOCK},
    }
