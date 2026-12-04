"""Features and inference for the pooled research model."""
from datetime import date
from functools import lru_cache
import math
import os
from pathlib import Path

from backend.valuation import load_model

ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = Path(os.environ.get("ESTATEIQ_EXPERIMENTAL_MODEL", ROOT / "models/pooled-experimental.joblib"))
FEATURES = ("building area", "bedrooms", "bathrooms", "lot area", "property age",
            "local typical value", "local-to-state value", "annual local market change")
LIMITATIONS = (
    "Research prototype trained on uneven public sale samples. Some sales have unverified "
    "qualification or undated structural features. Market inputs use revised Zillow observations."
)


def market_features(history, state_history, when):
    # A sale month's observation was unavailable for at least part of that month.
    cutoff = when.replace(day=1).isoformat()
    available = [item for item in history if item["month"] < cutoff]
    state_available = {item["month"]: item["typical_home_value"] for item in state_history if item["month"] < cutoff}
    values = {item["month"][:7]: item["typical_home_value"] for item in available}
    for latest in reversed(available):
        month = date.fromisoformat(latest["month"])
        prior = values.get(f"{month.year - 1:04d}-{month.month:02d}")
        state_value = state_available.get(latest["month"])
        local_value = latest["typical_home_value"]
        if prior and state_value and local_value > 0 and (when - month).days <= 120:
            return latest, (local_value, local_value / state_value, local_value / prior - 1)
    return None


def feature_row(area, beds, baths, lot, year, when, market):
    return (area, beds, baths, lot, when.year - year if year is not None else math.nan, *market)


def history_for(read, region_id):
    return read(
        "SELECT month, typical_home_value FROM observations WHERE region_id = ? ORDER BY month",
        (region_id,),
    )


@lru_cache(maxsize=2)
def load_experimental(path, modified):
    return load_model(path, modified)


def estimate_experimental(subject, market, state_region, when, read):
    if subject.property_type != "single_family":
        return None, "The experimental model is limited to single-family homes."
    if not ARTIFACT.is_file():
        return None, "The experimental model artifact is unavailable."
    if subject.lot_area is None or subject.year_built is None:
        return None, "Enter lot area and year built for the experimental estimate."
    bundle = load_experimental(ARTIFACT, ARTIFACT.stat().st_mtime_ns)
    if not bundle["evaluation"]["serve"]:
        return None, "The experimental model did not outperform the market baseline on the temporal holdout."
    if when.isoformat() < bundle["evaluation"]["temporal_holdout"]["first"]:
        return None, "The experimental model supports requests from the temporal test period onward."
    state = market["state"]
    geography_extrapolation = market["county_fips"] not in bundle["counties"]
    if geography_extrapolation and not bundle["evaluation"]["serve_geographic"]:
        return None, "Geographic holdout performance did not support estimates outside sampled counties."
    local_history = history_for(read, market["region_id"])
    state_history = history_for(read, state_region["region_id"])
    market_input = market_features(local_history, state_history, when)
    if market_input is None:
        return None, "Recent local and state market observations with a year of history are required."
    latest, market_values = market_input
    row = feature_row(subject.living_area, subject.bedrooms, subject.bathrooms, subject.lot_area,
                      subject.year_built, when, market_values)
    too_far = [name for name, value, (lower, upper) in zip(FEATURES, row, bundle["bounds"], strict=True)
               if not lower <= value <= upper]
    if too_far:
        return None, "Outside observed model support for " + ", ".join(too_far) + ". Try a different market or property."
    prediction = math.exp(float(bundle["model"].predict([row])[0]))
    if bundle["target"] == "ratio":
        prediction *= market_values[0]
    temporal_extrapolation = when.isoformat() > bundle["evaluation"]["temporal_holdout"]["last"]
    warnings = [LIMITATIONS]
    if geography_extrapolation:
        warnings.append("Geographic extrapolation outside sampled counties.")
    if temporal_extrapolation:
        warnings.append("Unvalidated temporal extrapolation beyond the latest held-out sale.")
    radius = bundle["radius"]
    return {
        "status": "experimental", "region": market, "model_version": bundle["version"],
        "method": bundle["evaluation"]["selected"], "scope": "Academic experimental prediction",
        "valuation_date": when.isoformat(), "data_through": latest["month"],
        "estimated_value": round(prediction), "price_per_sqft": round(prediction / subject.living_area, 2),
        "regional_typical_home_value": latest, "geographic_extrapolation": geography_extrapolation,
        "temporal_extrapolation": temporal_extrapolation, "training_state": state in bundle["states"],
        "lower": round(prediction * math.exp(-radius)), "upper": round(prediction * math.exp(radius)),
        "interval_target": .90, "observed_coverage": bundle["evaluation"]["temporal_holdout"]["model"]["interval_coverage"],
        "interval_note": "Exploratory range calibrated on historical residuals. Coverage is unverified for extrapolations.",
        "message": " ".join(warnings), "comparable_sales": [],
    }, None
