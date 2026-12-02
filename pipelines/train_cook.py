"""Train an explicitly historical Cook County single-family valuation model."""
import argparse
from collections import Counter
import csv
from datetime import date
import hashlib
import json
from pathlib import Path
import tempfile

import joblib
import numpy as np
from sklearn.ensemble import ExtraTreesRegressor, RandomForestRegressor, HistGradientBoostingRegressor
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.metrics import mean_absolute_error, root_mean_squared_error, r2_score, median_absolute_error
from sklearn.neighbors import NearestNeighbors
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

SOURCE = "https://datacatalog.cookcountyil.gov/d/5pge-nu6u"
ROOT = Path(__file__).resolve().parents[1]
ORIGIN = date(2015, 1, 1)
FEATURES = ("area", "lot", "bedrooms", "bathrooms", "age", "latitude", "longitude", "date")
CLASSES = {str(n) for n in range(202, 210)}
COVERAGE_TARGET = .90


def features(area, lot, beds, baths, age, lat, lon, when):
    return [np.log(area), np.log(lot), beds, baths, age, lat, lon, (when - ORIGIN).days]


def clean(path):
    rows = []
    counts = Counter()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for record in csv.DictReader(stream):
            counts["input"] += 1
            if (record["class"] not in CLASSES or record["multi_ind"] != "0"
                    or record["pure_market_filter"] != "1"):
                counts["ineligible"] += 1
                continue
            pin = record["pin"].strip()
            deed = record["doc_no"].strip()
            try:
                price, area, lot, beds, full, age, lat, lon = map(float, (
                    record["sale_price"], record["bldg_sf"], record["hd_sf"], record["beds"],
                    record["fbath"], record["age"], record["centroid_y"], record["centroid_x"],
                ))
                half = float(record["hbath"] or 0)
                when = date.fromisoformat(record["sale_date"][:10])
            except (TypeError, ValueError):
                counts["missing_or_invalid_features"] += 1
                continue
            if not (pin.isascii() and pin.isdecimal() and len(pin) == 14 and deed
                    and 10_000 <= price <= 10_000_000 and 300 <= area <= 20_000
                    and 300 <= lot <= 500_000 and 0 <= age <= 230
                    and 1 <= beds <= 12 and 1 <= full + half / 2 <= 12
                    and 41.45 <= lat <= 42.2 and -88.35 <= lon <= -87.4 and when >= ORIGIN):
                counts["outside_quality_limits"] += 1
                continue
            rows.append((when, pin, deed, features(area, lot, beds, full + half / 2, age, lat, lon, when), price, record["town_code"]))
    parcel_seen = set()
    deed_seen = set()
    distinct = []
    for row in sorted(rows):
        if row[1] in parcel_seen or row[2] in deed_seen:
            counts["repeat_parcel_or_deed"] += 1
            continue
        parcel_seen.add(row[1])
        deed_seen.add(row[2])
        distinct.append(row)
    counts["eligible_unique"] = len(distinct)
    return distinct, dict(counts)


def split(rows):
    if len(rows) < 400:
        raise ValueError("At least 400 qualifying unique parcels are required.")
    cuts = [rows[int(len(rows) * fraction)][0] for fraction in (.60, .75, .85)]
    if not cuts[0] < cuts[1] < cuts[2]:
        raise ValueError("Insufficient independent time windows.")
    groups = [
        [item for item in rows if item[0] < cuts[0]],
        [item for item in rows if cuts[0] <= item[0] < cuts[1]],
        [item for item in rows if cuts[1] <= item[0] < cuts[2]],
        [item for item in rows if cuts[2] <= item[0]],
    ]
    if min(map(len, groups)) < 40:
        raise ValueError("At least 40 eligible parcels are required in each period.")
    return [(np.array([item[3] for item in group]), np.array([item[4] for item in group]), group) for group in groups]


def scores(actual, expected):
    relative = (expected - actual) / actual * 100
    return {
        "mae_usd": float(mean_absolute_error(actual, expected)),
        "rmse_usd": float(root_mean_squared_error(actual, expected)),
        "r2": float(r2_score(actual, expected)),
        "median_absolute_error_usd": float(median_absolute_error(actual, expected)),
        "mean_absolute_percentage_error": float(np.mean(np.abs(relative))),
        "median_percentage_error": float(np.median(relative)),
        "n": len(actual),
    }


def neighbor_coordinates(data):
    return data[:, 5:7] * np.array([111.1, 83.1])


def comparison_coordinates(data):
    return np.column_stack((neighbor_coordinates(data), data[:, :4] * np.array([2.0, .35, .45, .55])))


def local_baselines(train_x, train_y):
    locality = NearestNeighbors(n_neighbors=25).fit(neighbor_coordinates(train_x))
    similar = NearestNeighbors(n_neighbors=15).fit(comparison_coordinates(train_x))
    return {
        "local_median": lambda x: np.median(train_y[locality.kneighbors(neighbor_coordinates(x), return_distance=False)], axis=1),
        "comparable_sales": lambda x: np.median(train_y[similar.kneighbors(comparison_coordinates(x), return_distance=False)], axis=1),
    }


def model_predictions(model, data):
    return np.exp(np.clip(model.predict(data), np.log(10000), np.log(10000000)))


def train(source, artifact, report_path):
    rows, counts = clean(source)
    (train_x, train_y, train_rows), (val_x, val_y, val), (cal_x, cal_y, cal), (test_x, test_y, test) = split(rows)
    candidates = {
        "linear": make_pipeline(StandardScaler(), LinearRegression()),
        "ridge": make_pipeline(StandardScaler(), Ridge(alpha=25)),
        "random_forest": RandomForestRegressor(n_estimators=85, min_samples_leaf=6, n_jobs=2, random_state=17),
        "extra_trees": ExtraTreesRegressor(n_estimators=85, min_samples_leaf=6, n_jobs=2, random_state=17),
        "hist_gradient_boosting": HistGradientBoostingRegressor(max_iter=150, max_leaf_nodes=31, random_state=17),
    }
    baselines = local_baselines(train_x, train_y)
    validation = {name: scores(val_y, baseline(val_x)) for name, baseline in baselines.items()}
    for name, current in candidates.items():
        current.fit(train_x, np.log(train_y))
        validation[name] = scores(val_y, model_predictions(current, val_x))
    winner = min(candidates, key=lambda name: validation[name]["mae_usd"])
    model = candidates[winner]
    calibration_prediction = model_predictions(model, cal_x)
    residuals = np.sort(np.abs(np.log(cal_y / calibration_prediction)))
    rank = min(len(residuals), int(np.ceil((len(residuals) + 1) * COVERAGE_TARGET)))
    radius = float(residuals[rank - 1])
    predicted = model_predictions(model, test_x)
    low, high = predicted * np.exp(-radius), predicted * np.exp(radius)
    test_coverage = float(np.mean((test_y >= low) & (test_y <= high)))
    baseline_test = {name: scores(test_y, baseline(test_x)) for name, baseline in baselines.items()}
    test_scores = scores(test_y, predicted)
    deploy = (
        validation[winner]["mae_usd"] < min(validation[name]["mae_usd"] for name in baselines)
        and test_scores["mae_usd"] < min(item["mae_usd"] for item in baseline_test.values())
        and test_coverage >= .85
    )
    split_date_ranges = {
        name: {"first": group[0][0].isoformat(), "last": group[-1][0].isoformat(), "n": len(group)}
        for name, group in (("train", train_rows), ("validation", val), ("calibration", cal), ("test", test))
    }
    price_segments = {}
    for bottom, top in ((0, 250000), (250000, 500000), (500000, 1000000), (1000000, float("inf"))):
        mask = (test_y >= bottom) & (test_y < top)
        if int(mask.sum()) >= 10:
            price_segments[f"{bottom}-{top}"] = scores(test_y[mask], predicted[mask])
    town_segments = {}
    town_codes = np.array([row[5] for row in test])
    for code in sorted(set(town_codes)):
        mask = town_codes == code
        if code and int(mask.sum()) >= 30:
            town_segments[code] = scores(test_y[mask], predicted[mask])
    with source.open("rb") as stream:
        version = "cook-historical-" + hashlib.file_digest(stream, "sha256").hexdigest()[:10]
    report = {
        "source_url": SOURCE, "scope": "Cook County IL one-family historical sales",
        "model_version": version, "selected_model": winner, "training_counts": counts,
        "time_splits": split_date_ranges, "validation": validation,
        "holdout_model": test_scores, "holdout_baselines": baseline_test,
        "interval_target": COVERAGE_TARGET, "holdout_interval_coverage": test_coverage,
        "holdout_by_price_range": price_segments, "holdout_by_township_code": town_segments,
        "deployment_approved": deploy,
        "limitations": "Archived sale period only. Location variables may reflect historic inequities. Individual explanations show model sensitivity, not causal effects.",
    }
    if deploy:
        bundle = {
            "model": model, "version": version, "radius": radius, "reference": np.median(train_x, axis=0),
            "minimum": np.min(train_x[:, :5], axis=0),
            "maximum": np.max(train_x[:, :5], axis=0),
            "geography": neighbor_coordinates(train_x),
            "sales": [(row[0].isoformat(), row[1], row[3], row[4]) for row in train_rows],
        }
        with tempfile.TemporaryDirectory(dir=artifact.parent) as temp:
            path = Path(temp) / artifact.name
            joblib.dump(bundle, path, compress=3)
            path.replace(artifact)
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: report[key] for key in ("model_version", "selected_model", "holdout_model", "holdout_baselines", "holdout_interval_coverage", "deployment_approved")}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "data/raw/cook/qualified-one-family-sales.csv")
    args = parser.parse_args()
    train(args.source, ROOT / "models/cook-historical.joblib", ROOT / "reports/cook-model.json")

