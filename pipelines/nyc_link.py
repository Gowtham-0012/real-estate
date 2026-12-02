"""Normalize official NYC sales and link BBLs to selected public property fields."""
import argparse
from collections import Counter
import csv
from datetime import date
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import urlopen

from pipelines.nyc_sales import BOROUGH_FIPS, positive_number

ROOT = Path(__file__).resolve().parents[1]
PLUTO = "64uk-42ks"
ASSESSMENT = "8y4t-faws"
SCHEMA = """
CREATE TABLE sales (
    id TEXT PRIMARY KEY, bbl TEXT NOT NULL, county_fips TEXT NOT NULL,
    address TEXT NOT NULL, unit TEXT, zip TEXT, neighborhood TEXT,
    building_class TEXT, sale_date TEXT NOT NULL, sale_price INTEGER NOT NULL,
    gross_sqft INTEGER, land_sqft INTEGER, year_built INTEGER,
    qualification TEXT NOT NULL
);
CREATE INDEX sales_recency ON sales(sale_date DESC, id);
CREATE INDEX sales_location ON sales(zip, building_class, sale_date DESC);
CREATE INDEX sales_parcel ON sales(bbl);
CREATE TABLE parcels (
    bbl TEXT PRIMARY KEY, latitude REAL, longitude REAL, floors REAL, year_built INTEGER,
    lot_sqft INTEGER, gross_sqft INTEGER, source TEXT NOT NULL
);
CREATE TABLE assessments (
    bbl TEXT NOT NULL, year INTEGER NOT NULL, land_assessed INTEGER,
    total_assessed INTEGER, taxable_assessed INTEGER, source TEXT NOT NULL,
    PRIMARY KEY(bbl, year)
);
"""


def integer(value):
    cleaned = positive_number(str(value or ""))
    return int(cleaned) if cleaned is not None and cleaned < 10**12 and cleaned == int(cleaned) else None


def source_rows(dataset, fields, clause):
    query = urlencode({"$select": fields, "$where": clause, "$limit": 5000})
    with urlopen(f"https://data.cityofnewyork.us/resource/{dataset}.json?{query}", timeout=35) as response:
        rows = json.load(response)
    if not isinstance(rows, list) or len(rows) >= 5000:
        raise ValueError(f"{dataset}: unexpected response or incomplete page")
    return rows


def unique_by(rows, key):
    groups = {}
    ambiguous = set()
    for row in rows:
        identity = key(row)
        if identity in groups and groups[identity] != row:
            ambiguous.add(identity)
        groups[identity] = row
    return {identity: row for identity, row in groups.items() if identity not in ambiguous}


def read_sales(path):
    counters = Counter()
    sales = {}
    with path.open(encoding="utf-8-sig", newline="") as source:
        for row in csv.DictReader(source):
            counters["input_rows"] += 1
            borough = row["borough"]
            block = integer(row["block"])
            lot = integer(row["lot"])
            if borough not in BOROUGH_FIPS or not block or block > 99999 or not lot or lot > 9999:
                counters["invalid_parcel"] += 1
                continue
            try:
                sold = date.fromisoformat(row["sale_date"][:10]).isoformat()
            except ValueError:
                counters["invalid_date"] += 1
                continue
            price = integer(row["sale_price"])
            if price is None:
                counters["nonpositive_or_invalid_price"] += 1
                continue
            bbl = f"{borough}{block:05d}{lot:04d}"
            unit = row["apartment_number"].strip().upper()
            address = " ".join(row["address"].split())
            postal = row["zip_code"].strip()
            postal = postal if re.fullmatch(r"[0-9]{5}", postal) and postal != "00000" else None
            building_class = row["building_class_at_time_of"].strip().upper() or None
            key = (bbl, unit, sold, price)
            identity = hashlib.sha256(repr(key).encode()).hexdigest()[:32]
            record = (
                identity, bbl, BOROUGH_FIPS[borough], address, unit or None, postal, row["neighborhood"].strip(),
                building_class, sold, price, integer(row["gross_square_feet"]), integer(row["land_square_feet"]),
                integer(row["year_built"]), "arm_length_unverified",
            )
            if key in sales:
                counters["repeated_sale_key"] += 1
                continue
            sales[key] = record
    return list(sales.values()), counters


def fetch_batch(dataset, fields, clause, failures):
    try:
        return source_rows(dataset, fields, clause)
    except (URLError, TimeoutError) as error:
        failures[f"{dataset}: {error}"] += 1
        return []


def join_parcels(db, bbls, year):
    failures = Counter()
    for start in range(0, len(bbls), 15):
        batch = bbls[start:start + 15]
        values = ",".join(batch)
        text_values = ",".join(f"'{bbl}'" for bbl in batch)
        locations = fetch_batch(PLUTO, "bbl,latitude,longitude,numfloors,yearbuilt,lotarea,bldgarea", f"bbl in ({values})", failures)
        for bbl, row in unique_by(locations, lambda item: str(integer(item["bbl"]))).items():
            lat = float(row.get("latitude", "nan"))
            lon = float(row.get("longitude", "nan"))
            if not (40.4 < lat < 41 and -74.3 < lon < -73.6):
                lat = lon = None
            db.execute("INSERT INTO parcels VALUES (?,?,?,?,?,?,?,?)", (
                bbl, lat, lon, float(row["numfloors"]) if row.get("numfloors") else None,
                integer(row.get("yearbuilt")), integer(row.get("lotarea")), integer(row.get("bldgarea")), PLUTO,
            ))
        assessments = fetch_batch(ASSESSMENT, "parid,curactland,curacttot,curtxbtot", f"year='{year}' and rectype=1 and parid in ({text_values})", failures)
        for bbl, row in unique_by(assessments, lambda item: item["parid"]).items():
            db.execute("INSERT INTO assessments VALUES (?,?,?,?,?,?)", (
                bbl, year, integer(row.get("curactland")), integer(row.get("curacttot")),
                integer(row.get("curtxbtot")), ASSESSMENT,
            ))

    return dict(failures)


def build(sales_path, output, report, link_limit, year):
    sales, counters = read_sales(sales_path)
    bbls = list(dict.fromkeys(row[1] for row in sales))[:link_limit]
    with TemporaryDirectory(dir=output.parent) as temp:
        staged = Path(temp) / output.name
        db = sqlite3.connect(staged)
        try:
            db.executescript(SCHEMA)
            db.executemany("INSERT INTO sales VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", sales)
            failures = join_parcels(db, bbls, year)
            counts = {table: db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in ("sales", "parcels", "assessments")}
            db.commit()
        finally:
            db.close()
        staged.replace(output)
    result = {
        "source_rows": dict(counters), "linked_parcel_requests": len(bbls), **counts,
        "assessment_year": year, "model_eligible": 0, "source_batch_failures": failures,
        "limitation": "No sale qualification flag. Current parcel characteristics and linked assessment references are excluded from training.",
        "sources": {key: f"https://data.cityofnewyork.us/d/{key}" for key in ("usep-8jbt", PLUTO, ASSESSMENT)},
    }
    report.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sales", type=Path, default=ROOT / "data/raw/nyc/usep-8jbt-recent-sample.csv")
    parser.add_argument("--link-limit", type=int, default=300)
    parser.add_argument("--assessment-year", type=int, required=True)
    args = parser.parse_args()
    if not 0 <= args.link_limit <= 33000 or not 2019 <= args.assessment_year <= 2100:
        parser.error("Invalid link limit or assessment year")
    build(args.sales, ROOT / "data/processed/nyc-sales.sqlite3", ROOT / "reports/nyc-linkage.json",
          args.link_limit, args.assessment_year)

