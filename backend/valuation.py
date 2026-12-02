"""Serve a gated Cook County historical model with evidence and supported date bounds."""
from datetime import date
from functools import lru_cache
import math
import json
import os
from pathlib import Path

from jurisdiction.cook import contains

ROOT = Path(__file__).resolve().parents[1]
MODEL = Path(os.environ.get("ESTATEIQ_COOK_MODEL", ROOT / "models/cook-historical.joblib"))
REPORT = Path(os.environ.get("ESTATEIQ_COOK_METRICS", ROOT / "reports/cook-model.json"))
LABELS = ("Building area", "Lot area", "Bedrooms", "Bathrooms", "Property age", "Location", "Valuation date")


def metrics():
    if not REPORT.is_file():
        return {"deployed_models": [], "status": "No model has completed eligibility and evaluation checks."}
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    deployed = [report["model_version"]] if report["deployment_approved"] and MODEL.is_file() else []
    return {"deployed_models": deployed, "status": "Historical Cook County model available." if deployed else
            "The historical Cook County model has not passed the deployment gate.", "evaluation": report}


@lru_cache(maxsize=2)
def load_model(path, modified):
    import joblib
    return joblib.load(path)


def estimate_cook(subject, region):
    if region["county_fips"] != "17031" or subject.property_type != "single_family":
        return None, "Individual valuation is unavailable. This market or property type has no approved model."
    state = metrics()
    if not state["deployed_models"]:
        return None, "Individual valuation is unavailable. The Cook County model has not passed deployment checks."
    report = state["evaluation"]
    dates = report["time_splits"]["test"]
    first, last = dates["first"], dates["last"]
    when = subject.valuation_date or date.today()
    if not first <= when.isoformat() <= last:
        return None, f"Current valuation is unavailable. The model was validated only for historical dates from {first} to {last}."
    if None in (subject.lot_area, subject.year_built, subject.latitude, subject.longitude):
        return None, "Historical estimates require lot area, year built, and parcel latitude and longitude."
    if subject.year_built > when.year:
        return None, "Year built must be on or before the historical valuation year."
    try:
        in_county = contains(subject.latitude, subject.longitude)
    except (OSError, ValueError, KeyError) as error:
        return None, "Individual valuation is unavailable. The Cook County boundary could not be verified."
    if not in_county:
        return None, "The supplied coordinates fall outside the Cook County boundary."
    import numpy as np
    from pipelines.train_cook import features, model_predictions, neighbor_coordinates
    bundle = load_model(MODEL, MODEL.stat().st_mtime_ns)
    if bundle["version"] != report["model_version"]:
        return None, "The model and its evaluation report versions differ."
    vector = np.array([features(
        subject.living_area, subject.lot_area, subject.bedrooms, subject.bathrooms,
        when.year - subject.year_built, subject.latitude, subject.longitude, when,
    )])
    if np.any(vector[:, :5] < bundle["minimum"]) or np.any(vector[:, :5] > bundle["maximum"]):
        return None, "The supplied property characteristics fall outside the evaluated training range."
    local_distance = np.linalg.norm(bundle["geography"] - neighbor_coordinates(vector), axis=1)
    if np.count_nonzero(local_distance <= 2.5) < 15:
        return None, "The model has insufficient nearby sales evidence for these coordinates."
    median = float(model_predictions(bundle["model"], vector)[0])
    effects = []
    for label, indexes in zip(LABELS, ((0,), (1,), (2,), (3,), (4,), (5, 6), (7,)), strict=True):
        reference = vector.copy()
        reference[:, indexes] = bundle["reference"][list(indexes)]
        difference = median - float(model_predictions(bundle["model"], reference)[0])
        effects.append({"factor": label, "difference_usd": round(difference)})
    effects.sort(key=lambda effect: -abs(effect["difference_usd"]))
    radius = bundle["radius"]
    comparables = []
    for index in np.flatnonzero(local_distance <= 2.5):
        sold, parcel, comparable, price = bundle["sales"][index]
        days = (when - date.fromisoformat(sold)).days
        distance = local_distance[index]
        area_difference = abs(math.exp(comparable[0] - vector[0, 0]) - 1)
        if not 0 < days <= 1095 or area_difference > .4:
            continue
        score = 1 - .5 * distance / 2.5 - .35 * area_difference / .4 - .15 * days / 1095
        comparables.append({
            "parcel_id": parcel, "sale_date": sold, "sale_price": price, "distance_km": round(distance, 2),
            "building_sqft": round(math.exp(comparable[0])), "similarity_score": round(float(score), 3),
            "latitude": comparable[5], "longitude": comparable[6],
        })
    comparables.sort(key=lambda row: (-row["similarity_score"], row["parcel_id"]))
    return {
        "status": "estimated", "scope": "Historical estimate", "valuation_date": when.isoformat(),
        "estimated_value": round(median), "price_per_sqft": round(median / subject.living_area, 2),
        "lower": round(median * np.exp(-radius)), "upper": round(median * np.exp(radius)),
        "interval_target": report["interval_target"], "observed_coverage": report["holdout_interval_coverage"],
        "nearby_training_count": int(np.count_nonzero(local_distance <= 2.5)),
        "model_version": bundle["version"], "factors": effects,
        "comparable_sales": comparables[:4],
        "comparable_method": "Assessor-qualified sales ranked by distance, building area, and recency. Prices are recorded sale amounts.",
        "explanation": "Each difference compares the model prediction after changing one feature to its training median. The differences need not add together and describe model sensitivity.",
        "source_url": report["source_url"], "land_value": None, "building_value": None,
        "breakdown_status": "Land and building market values are unavailable. Local land and replacement-cost evidence has not been validated.",
    }, None


