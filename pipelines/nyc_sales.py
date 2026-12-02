"""Profile NYC Department of Finance rolling sales without retaining owner data."""
import argparse
from collections import Counter
import csv
from datetime import date
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path

SOURCE = "https://data.cityofnewyork.us/dataset/NYC-Citywide-Rolling-Calendar-Sales/usep-8jbt"
BOROUGH_FIPS = {"1": "36061", "2": "36005", "3": "36047", "4": "36081", "5": "36085"}
REQUIRED = {
    "borough", "block", "lot", "sale_date", "sale_price", "gross_square_feet",
    "zip_code", "building_class_at_time_of",
}


def positive_number(value):
    try:
        number = Decimal(value.strip().replace(",", ""))
    except InvalidOperation:
        return None
    return number if number.is_finite() and number > 0 else None


def profile(path):
    counters = Counter()
    counties = Counter()
    seen = set()
    earliest = latest = None
    with path.open("rb") as stream:
        checksum = hashlib.file_digest(stream, "sha256").hexdigest()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not REQUIRED.issubset(reader.fieldnames or []):
            raise ValueError(f"{path.name}: NYC sales columns missing")
        for row in reader:
            counters["rows"] += 1
            if None in row or any(value is None for value in row.values()):
                counters["malformed_rows"] += 1
                continue
            county = BOROUGH_FIPS.get(row["borough"].strip())
            block = row["block"].strip()
            lot = row["lot"].strip()
            if not (county and block.isascii() and block.isdecimal() and lot.isascii() and lot.isdecimal()
                    and 0 < int(block) < 100000 and 0 < int(lot) < 10000):
                counters["invalid_parcel_identifiers"] += 1
                continue
            try:
                sale_date = date.fromisoformat(row["sale_date"][:10])
            except ValueError:
                counters["invalid_sale_dates"] += 1
                continue
            price = positive_number(row["sale_price"])
            if price is None:
                counters["missing_or_nonpositive_sale_prices"] += 1
                continue
            key = (county, int(block), int(lot), row.get("apartment_number", "").strip(), sale_date, price)
            if key in seen:
                counters["repeated_sale_keys"] += 1
                continue
            seen.add(key)
            counties[county] += 1
            earliest = sale_date if earliest is None else min(sale_date, earliest)
            latest = sale_date if latest is None else max(sale_date, latest)
            if positive_number(row["gross_square_feet"]) is None:
                counters["missing_or_nonpositive_gross_area"] += 1
            postal = row["zip_code"].strip()
            if not (len(postal) == 5 and postal.isascii() and postal.isdecimal() and postal != "00000"):
                counters["missing_or_invalid_zip"] += 1
            if not row["building_class_at_time_of"].strip():
                counters["missing_building_class_at_sale"] += 1
    return {
        "source": "NYC Department of Finance", "source_url": SOURCE, "file": path.name,
        "sha256": checksum, "update_frequency": "Monthly rolling feed",
        "earliest_sale_date": earliest.isoformat() if earliest else None,
        "latest_sale_date": latest.isoformat() if latest else None,
        "counts": dict(counters), "positive_price_unique_keys_by_county_fips": dict(sorted(counties.items())),
        "valuation_eligibility": "Unverified. Sale qualification and point-in-time property feature checks pending.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    report = json.dumps(profile(args.snapshot), indent=2) + "\n"
    if args.report:
        if args.report.resolve() == args.snapshot.resolve():
            parser.error("Report path must differ from the input path")
        args.report.write_text(report, encoding="utf-8")
    print(report, end="")

