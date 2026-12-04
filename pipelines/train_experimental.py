"""Train and evaluate the pooled academic model using only existing local data."""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import date
import hashlib
import json
import math
from pathlib import Path
import sqlite3

import joblib
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error

from backend.experimental import feature_row, history_for, market_features
from pipelines.train_cook import clean

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw"
PROCESSED = ROOT / "data/processed"


def csv_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def number(value):
    try:
        result = float(value)
        return result if math.isfinite(result) else math.nan
    except (ValueError, TypeError):
        return math.nan


def raw_records(catalog):
    # Cook training helper already filters qualified classes, repeated deeds and parcels.
    archived, _ = clean(RAW / "cook/qualified-one-family-sales.csv")
    for when, pin, _, values, price, _ in archived:
        area, lot, beds, baths, age, *_ = values
        yield "Cook archive", "IL", "17031", pin, when.isoformat(), price, math.exp(area), beds, baths, math.exp(lot), when.year - age

    improvements = defaultdict(list)
    for row in csv_rows(RAW / "cook/recent-improvement-characteristics-2025-sample.csv"):
        improvements[row["pin"]].append(row)
    sales = list(csv_rows(RAW / "cook/recent-parcel-sales-2026-sample.csv"))
    deeds = Counter(row["doc_no"] for row in sales)
    parcels = Counter(row["pin"] for row in sales)
    for sale in sales:
        pin = sale["pin"]
        matches = improvements[pin]
        if len(matches) != 1 or parcels[pin] != 1 or deeds[sale["doc_no"]] != 1 or not sale["doc_no"]:
            continue
        row = matches[0]
        if row["pin_is_multicard"] != "false" or number(row["year"]) >= int(sale["sale_date"][:4]):
            continue
        if row["class"] != sale["class"] or row["class"] not in {str(n) for n in range(202, 210)}:
            continue
        baths = number(row["char_fbath"]) + number(row["char_hbath"]) / 2
        yield ("Cook recent", "IL", "17031", pin, sale["sale_date"], sale["sale_price"], row["char_bldg_sf"],
               row["char_beds"], baths, row["char_land_sf"], row["char_yrblt"])

    for row in csv_rows(RAW / "dc/qualified-sales-zhvi-2026-audit.csv"):
        yield ("DC CAMA", "DC", "11001", row["parcel_key"], row["sale_date"], row["sale_price"],
               row["gross_building_area"], row["bedrooms"], row["bathrooms"], row["lot_area"], row["average_year_built"])

    for row in csv_rows(RAW / "pennsylvania/philadelphia-opa-2026-audit.csv"):
        if row["category_code_description"] != "SINGLE FAMILY":
            continue
        if not row["assessment_date"] or row["assessment_date"][:10] > row["sale_date"][:10]:
            continue
        yield ("Philadelphia OPA", "PA", "42101", row["parcel_number"], row["sale_date"], row["sale_price"],
               row["total_livable_area"], row["number_of_bedrooms"], row["number_of_bathrooms"], row["total_area"],
               row["year_built"])

    # NYC does not supply bedroom or bathroom counts. Both models handle missing features.
    for row in catalog.execute("""SELECT county_fips, bbl, sale_date, sale_price, gross_sqft,
                                  bedrooms, bathrooms, land_sqft, year_built FROM records
                                  WHERE state='NY' AND single_family=1 AND bbl IS NOT NULL"""):
        yield ("NYC rolling sales", "NY", *row)


def prepare(market, catalog):
    market.row_factory = sqlite3.Row
    def read(query, args):
        return [dict(item) for item in market.execute(query, args)]

    states = {row["state"]: row["region_id"] for row in read("SELECT state,region_id FROM regions WHERE level='state'", ())}
    counties = {row["county_fips"]: row["region_id"] for row in read("SELECT county_fips,region_id FROM regions WHERE level='county'", ())}
    history_cache = {}
    feature_cache = {}
    used = set()
    accepted = []
    rejected = Counter()
    for source, state, county, parcel, sold, *details in sorted(raw_records(catalog), key=lambda item: item[4]):
        try:
            when = date.fromisoformat(sold[:10])
        except ValueError:
            rejected[source] += 1
            continue
        price, area, beds, baths, lot, year = map(number, details)
        key = (state, county, parcel)
        if (not parcel or key in used or not 25_000 <= price <= 10_000_000 or not 300 <= area <= 12_000
                or (math.isfinite(lot) and not 200 <= lot <= 300_000)
                or (math.isfinite(year) and not 1700 <= year <= when.year)
                or (math.isfinite(beds) and not 1 <= beds <= 12)
                or (math.isfinite(baths) and not .5 <= baths <= 12)
                or (source != "NYC rolling sales" and not all(map(math.isfinite, (beds, baths, lot, year))))):
            rejected[source] += 1
            continue
        region_ids = (counties.get(county), states.get(state))
        if None in region_ids:
            rejected[source] += 1
            continue
        for region in region_ids:
            if region not in history_cache:
                history_cache[region] = history_for(read, region)
        feature_key = (county, when)
        if feature_key not in feature_cache:
            feature_cache[feature_key] = market_features(*(history_cache[r] for r in region_ids), when)
        market_input = feature_cache[feature_key]
        if market_input is None:
            rejected[source] += 1
            continue
        _, values = market_input
        vector = feature_row(area, beds, baths, lot, year if math.isfinite(year) else None, when, values)
        accepted.append((source, state, county, when.isoformat(), price, vector))
        used.add(key)
    return accepted, rejected


def scores(y, p):
    return {
        "n": len(y), "mae": float(mean_absolute_error(y, p)), "rmse": float(root_mean_squared_error(y, p)),
        "r2": float(r2_score(y, p)), "median_ape": float(np.median(np.abs(y - p) / y)),
    }


def make_model(name):
    if name == "Random Forest":
        return RandomForestRegressor(n_estimators=100, min_samples_leaf=12, max_features=.8,
                                     random_state=41, n_jobs=2)
    return HistGradientBoostingRegressor(max_iter=180, max_leaf_nodes=23, min_samples_leaf=30,
                                         l2_regularization=1, random_state=41)


def train(artifact, report_path):
    with sqlite3.connect((PROCESSED / "market.sqlite3").as_uri() + "?mode=ro", uri=True) as market, \
         sqlite3.connect((PROCESSED / "property-catalog.sqlite3").as_uri() + "?mode=ro", uri=True) as catalog:
        records, rejected = prepare(market, catalog)
        ct_excluded = catalog.execute("SELECT count(*) FROM records WHERE state='CT' AND single_family=1 "
                                      "AND qualification='no_nonuse_code_reported' AND gross_sqft IS NULL").fetchone()[0]
    x = np.array([item[5] for item in records])
    y = np.array([item[4] for item in records])
    state = np.array([item[1] for item in records])
    county = np.array([item[2] for item in records])
    dates = np.array([item[3] for item in records])
    index = x[:, 5]
    recent = sorted(dates[dates >= "2026-01-01"])
    cuts = [recent[int(len(recent) * p)] for p in (.45, .65, .80)]
    if len(set(cuts)) != 3:
        raise ValueError("Insufficient distinct temporal windows.")
    train_mask = dates < cuts[0]
    validation = (dates >= cuts[0]) & (dates < cuts[1])
    calibration = (dates >= cuts[1]) & (dates < cuts[2])
    temporal_test = dates >= cuts[2]
    earlier = dates < cuts[1]
    states = sorted(set(state))
    results = {}
    for family in ("Random Forest", "HistGradientBoosting"):
        for target in ("direct", "ratio"):
            label = f"{family} ({target})"

            def fit(mask):
                model = make_model(family)
                # Give each observed geography equal total weight within the training fold.
                counts = Counter(state[mask])
                weights = np.array([int(mask.sum()) / (len(counts) * counts[s]) for s in counts])
                weight_by_state = dict(zip(counts, weights, strict=True))
                fit_target = np.log(y[mask] / index[mask]) if target == "ratio" else np.log(y[mask])
                return model.fit(x[mask], fit_target, sample_weight=[weight_by_state[s] for s in state[mask]])

            def predict(model, mask):
                price = np.exp(model.predict(x[mask]))
                return price * index[mask] if target == "ratio" else price

            temporal_prediction = predict(fit(train_mask), validation)
            geographic = {}
            for held in states:
                testing = validation & (state == held)
                if np.count_nonzero(testing) < 20:
                    continue
                prediction = predict(fit(train_mask & (state != held)), testing)
                geographic[held] = scores(y[testing], prediction)
            results[label] = {
                "validation": scores(y[validation], temporal_prediction), "geographic_validation": geographic,
                "selection_score": float(np.mean([np.median(np.abs(y[validation] - temporal_prediction) / y[validation]),
                    *[summary["median_ape"] for summary in geographic.values()]])),
            }
            print(label, results[label]["selection_score"], flush=True)

    selected = min(results, key=lambda label: results[label]["selection_score"])
    family, target = selected.rsplit(" (", 1)
    target = target[:-1]
    model = fit(earlier)
    predicted = predict(model, temporal_test)
    residuals = np.abs(np.log(y[calibration] / predict(model, calibration)))
    conformal_rank = min(len(residuals), math.ceil((len(residuals) + 1) * .90))
    radius = float(np.sort(residuals)[conformal_rank - 1])
    actual = y[temporal_test]
    temporal = scores(actual, predicted)
    temporal["interval_coverage"] = float(np.mean(np.abs(np.log(actual / predicted)) <= radius))
    baseline = scores(actual, index[temporal_test])
    geographic = {}
    for held in states:
        testing = temporal_test & (state == held)
        training = earlier & (state != held)
        calibrating = calibration & (state != held)
        if np.count_nonzero(testing) < 20:
            continue
        holdout_model = fit(training)
        holdout_prediction = predict(holdout_model, testing)
        residual = np.abs(np.log(y[calibrating] / predict(holdout_model, calibrating)))
        fold_rank = min(len(residual), math.ceil((len(residual) + 1) * .90))
        fold_radius = np.sort(residual)[fold_rank - 1]
        fold_scores = scores(y[testing], holdout_prediction)
        fold_scores["interval_coverage"] = float(np.mean(np.abs(np.log(y[testing] / holdout_prediction)) <= fold_radius))
        geographic[held] = {"model": fold_scores, "baseline": scores(y[testing], index[testing])}
    # The geographic gate compares typical absolute error across the held-out geographies.
    geo_pass = bool(geographic) and np.mean([g["model"]["median_ape"] for g in geographic.values()]) < np.mean(
        [g["baseline"]["median_ape"] for g in geographic.values()])
    evaluation = {
        "selected": selected, "candidates": results,
        "accepted": dict(Counter(item[0] for item in records)), "rejected_after_source_filters": dict(rejected),
        "ct_single_family_excluded_without_building_area": ct_excluded,
        "states": states, "counties": sorted(set(county[earlier])),
        "windows": {name: {"first": str(min(dates[m])), "last": str(max(dates[m])), "n": int(m.sum())}
                    for name,m in (("fit",train_mask),("validation",validation),("calibration",calibration),("test",temporal_test))},
        "temporal_holdout": {"first": str(min(dates[temporal_test])), "last": str(max(dates[temporal_test])),
                             "model": temporal, "baseline": baseline,
                             "by_state": {s: scores(y[temporal_test & (state == s)],
                                                    predicted[state[temporal_test] == s])
                                          for s in states if np.count_nonzero(temporal_test & (state == s)) >= 2}},
        "geographic_holdouts": geographic,
        "serve": temporal["mae"] < baseline["mae"] and temporal["median_ape"] < baseline["median_ape"],
        "serve_geographic": bool(geo_pass),
    }
    # Empirical limits on the fit rows screen grossly unsupported inputs at inference.
    bounds = list(zip(np.nanmin(x[earlier], axis=0).tolist(), np.nanmax(x[earlier], axis=0).tolist(), strict=True))
    version = "pooled-experimental-" + hashlib.sha256(
        Path(__file__).read_bytes() + json.dumps(evaluation, sort_keys=True).encode()).hexdigest()[:10]
    evaluation["version"] = version
    artifact.parent.mkdir(parents=True, exist_ok=True)
    staged = artifact.with_suffix(".tmp")
    joblib.dump({"model": model,"target": target,"version": version,"radius": radius,"bounds": bounds,
                 "states": sorted(set(state[earlier])), "counties": evaluation["counties"], "evaluation": evaluation},
                staged, compress=3)
    staged.replace(artifact)
    report_path.write_text(json.dumps(evaluation, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"selected": selected, "temporal": temporal, "baseline": baseline, "geographic": geographic,
                      "serve": evaluation["serve"], "serve_geographic": evaluation["serve_geographic"]}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact", type=Path, default=ROOT / "models/pooled-experimental.joblib")
    parser.add_argument("--report", type=Path, default=ROOT / "reports/pooled-experimental.json")
    args = parser.parse_args()
    train(args.artifact, args.report)
