"""Combine processed NYC sales and qualified external samples into a local catalog."""
import csv
from datetime import date
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory

from pipelines.nyc_link import integer

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
NYC = "https://data.cityofnewyork.us/d/usep-8jbt"
COOK = "https://datacatalog.cookcountyil.gov/d/5pge-nu6u"
CT = "https://data.ct.gov/d/5mzw-sjtu"
COLUMNS = (
    "id", "state", "bbl", "county_fips", "address", "unit", "zip", "neighborhood", "building_class",
    "sale_date", "sale_price", "gross_sqft", "land_sqft", "year_built", "qualification", "latitude",
    "longitude", "floors", "coordinate_source", "assessment_year", "land_assessed", "total_assessed",
    "taxable_assessed", "assessed_improvement_difference", "assessment_source", "source_url",
    "bedrooms", "bathrooms", "single_family",
)


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def identifier(*parts):
    return hashlib.sha256(repr(parts).encode()).hexdigest()[:32]


def cook_records(path):
    for row in rows(path):
        pin, deed, when = row["pin"], row["doc_no"], row["sale_date"][:10]
        price = integer(row["sale_price"])
        if not (re.fullmatch(r"[0-9]{14}", pin) and deed and price and row["pure_market_filter"] == "1"
                and row["multi_ind"] == "0" and row["class"] in set(map(str, range(202, 210)))):
            continue
        sold = date.fromisoformat(when)
        lat, lon = (float(row[field]) if row[field] else None for field in ("centroid_y", "centroid_x"))
        if lat is None or lon is None or not (41.45 <= lat <= 42.2 and -88.35 <= lon <= -87.4):
            lat = lon = None
        full, half = row["fbath"], row["hbath"]
        yield {
            "id": identifier("IL", pin, deed, when), "state": "IL", "bbl": pin, "county_fips": "17031",
            "address": "", "neighborhood": "Cook County", "building_class": row["class"],
            "sale_date": when, "sale_price": price, "gross_sqft": integer(row["bldg_sf"]),
            "land_sqft": integer(row["hd_sf"]), "year_built": sold.year - int(float(row["age"])) if row["age"] else None,
            "latitude": lat, "longitude": lon, "coordinate_source": COOK, "qualification": "assessor_qualified",
            "source_url": COOK, "single_family": 1, "bedrooms": integer(row["beds"]),
            "bathrooms": float(full) + float(half or 0) / 2 if full else None,
        }


def connecticut_records(path):
    for row in rows(path):
        when, price = row["daterecorded"][:10], integer(row["saleamount"])
        if not price or not row["town"] or not row["serialnumber"]:
            continue
        date.fromisoformat(when)
        coordinates = re.fullmatch(r"POINT \((-?[0-9.]+) (-?[0-9.]+)\)", row["geo_coordinates"])
        lon, lat = map(float, coordinates.groups()) if coordinates else (None, None)
        if lat is None or lon is None or not (40.9 <= lat <= 42.2 and -74 <= lon <= -71.5):
            lat = lon = None
        yield {
            "id": identifier("CT", row["town"], row["serialnumber"]), "state": "CT",
            "address": row["address"], "neighborhood": row["town"],
            "building_class": row["residentialtype"] or row["propertytype"],
            "sale_date": when, "sale_price": price, "latitude": lat, "longitude": lon,
            "coordinate_source": CT, "total_assessed": integer(row["assessedvalue"]), "assessment_source": CT,
            "qualification": "nonuse_code_present" if row["nonusecode"].strip() else "no_nonuse_code_reported",
            "source_url": CT, "single_family": int(row["residentialtype"] == "Single Family"),
        }


def build(processed, cook_path, ct_path):
    with TemporaryDirectory(dir=processed) as temp:
        path = Path(temp) / "property-catalog.sqlite3"
        db = sqlite3.connect(path.as_uri(), uri=True)
        try:
            db.execute("ATTACH DATABASE ? AS ny", ((processed / "nyc-sales.sqlite3").resolve().as_uri() + "?mode=ro",))
            db.execute("""
                CREATE TABLE records AS SELECT
                    s.id, 'NY' AS state, s.bbl, s.county_fips, s.address, s.unit, s.zip, s.neighborhood, s.building_class,
                    s.sale_date, s.sale_price, s.gross_sqft, s.land_sqft, s.year_built, s.qualification, p.latitude, p.longitude,
                    p.floors, p.source AS coordinate_source, a.year AS assessment_year, a.land_assessed, a.total_assessed,
                    a.taxable_assessed, CASE WHEN a.total_assessed >= a.land_assessed THEN a.total_assessed-a.land_assessed END
                    AS assessed_improvement_difference, a.source AS assessment_source, ? AS source_url,
                    CAST(NULL AS INTEGER) AS bedrooms, CAST(NULL AS REAL) AS bathrooms,
                    CASE WHEN s.building_class GLOB 'A[0-9]' THEN 1 ELSE 0 END AS single_family
                FROM ny.sales s LEFT JOIN ny.parcels p USING(bbl)
                LEFT JOIN ny.assessments a ON a.bbl=s.bbl
                    AND a.year=(SELECT MAX(year) FROM ny.assessments WHERE bbl=s.bbl)
            """, (NYC,))
            db.execute("CREATE UNIQUE INDEX records_id ON records(id)")
            marks = ",".join("?" for _ in COLUMNS)
            for record_stream in (cook_records(cook_path), connecticut_records(ct_path)):
                db.executemany(f"INSERT OR IGNORE INTO records VALUES ({marks})",
                               (tuple(row.get(field) for field in COLUMNS) for row in record_stream))
            db.executescript("""
                CREATE INDEX records_state_date ON records(state, sale_date DESC, id);
                CREATE INDEX records_parcel ON records(state,bbl,unit);
                CREATE INDEX records_local ON records(state,zip,building_class,sale_date DESC);
            """)
            counts = dict(db.execute("SELECT state, COUNT(*) FROM records GROUP BY state"))
            db.commit()
        finally:
            db.close()
        path.replace(processed / path.name)
    return counts


if __name__ == "__main__":
    counts = build(DATA / "processed", DATA / "raw/cook/qualified-one-family-sales.csv",
                   DATA / "raw/connecticut/real-estate-sales-2024-sample.csv")
    print(json.dumps(counts, indent=2))


