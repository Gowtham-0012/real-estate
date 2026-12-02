"""Import local Zillow ZHVI snapshots into a normalized SQLite database."""
import argparse
from collections import Counter
import csv
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
ZILLOW = "https://www.zillow.com/research/data/"
STATES = dict(zip(
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split(),
    zip(
        "01 02 04 05 06 08 09 10 11 12 13 15 16 17 18 19 20 21 22 23 24 25 26 27 28 29 30 31 32 33 34 35 36 37 38 39 40 41 42 44 45 46 47 48 49 50 51 53 54 55 56".split(),
        "Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|District of Columbia|Florida|Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming".split("|"),
        strict=True,
    ),
    strict=True,
))
POSTAL_BY_NAME = {name.casefold(): postal for postal, (_, name) in STATES.items()}
LEVELS = {"country", "msa", "state", "county", "city", "zip", "neighborhood"}
MEASURE = "_zhvi_uc_sfrcondo_tier_0.33_0.67_sm_sa_month"
SCHEMA = """
CREATE TABLE sources (
    filename TEXT PRIMARY KEY, source_url TEXT NOT NULL, sha256 TEXT NOT NULL,
    download_date TEXT, effective_date TEXT, update_frequency TEXT NOT NULL,
    usage TEXT NOT NULL
);
CREATE TABLE regions (
    region_id TEXT PRIMARY KEY, level TEXT NOT NULL, name TEXT NOT NULL,
    state TEXT, state_fips TEXT, county_name TEXT, county_fips TEXT, city TEXT,
    zip TEXT, metro TEXT, size_rank INTEGER, filename TEXT NOT NULL REFERENCES sources
);
CREATE TABLE observations (
    region_id TEXT REFERENCES regions, month TEXT, typical_home_value REAL NOT NULL
    CHECK (typical_home_value > 0),
    PRIMARY KEY (region_id, month)
) WITHOUT ROWID;
CREATE TABLE coverage (
    state TEXT PRIMARY KEY, state_fips TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
    status TEXT NOT NULL, latest_market_month TEXT
);
"""


def clean(value):
    return " ".join((value or "").split()) or None


def value_as_price(raw):
    try:
        price = float(raw)
    except (ValueError, TypeError):
        return None
    return price if 0 < price < float("inf") else None


def load_file(connection, path):
    with path.open("rb") as source:
        checksum = hashlib.file_digest(source, "sha256").hexdigest()
    stats = Counter()
    types = Counter()
    states_seen = set()
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        columns = reader.fieldnames or []
        required = {"RegionID", "RegionType", "RegionName", "SizeRank"}
        months = sorted(c for c in columns if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", c))
        if not required.issubset(columns) or not months or len(set(columns)) != len(columns):
            raise ValueError(f"{path.name}: invalid Zillow market CSV header")
        for month in months:
            current = date.fromisoformat(month)
            if (current.fromordinal(current.toordinal() + 1)).month == current.month:
                raise ValueError(f"{path.name}: {month} is not a month-end date")
        connection.execute("INSERT INTO sources VALUES (?, ?, ?, NULL, NULL, ?, ?)", (
            path.name, ZILLOW, checksum, "Monthly", "Review Zillow Research usage terms before publication",
        ))
        for row in reader:
            stats["rows_read"] += 1
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"{path.name}:{reader.line_num}: malformed CSV row")
            level = row["RegionType"].strip().lower()
            types[level] += 1
            name = clean(row["RegionName"])
            identifier = row["RegionID"].strip()
            postal = POSTAL_BY_NAME.get(name.casefold()) if level == "state" and name else (
                clean(row.get("State")) or clean(row.get("StateName"))
            )
            state_fips = STATES.get(postal, (None, None))[0]
            county_name = name if level == "county" else clean(row.get("CountyName"))
            county_fips = None
            if level == "county":
                county_code = row.get("MunicipalCodeFIPS", "").strip()
                if state_fips and row.get("StateCodeFIPS") == state_fips and re.fullmatch(r"[0-9]{3}", county_code) and county_code != "000":
                    county_fips = state_fips + county_code
            zip_code = name if level == "zip" else None
            stats["missing_cells"] += sum(not row[month].strip() for month in months)
            if (level not in LEVELS or not name or not re.fullmatch(r"[0-9]+", identifier)
                    or (level != "country" and not state_fips)
                    or (level == "county" and not county_fips)
                    or (zip_code and not re.fullmatch(r"[0-9]{5}", zip_code))):
                stats["invalid_regions"] += 1
                continue
            region_id = f"{level}:{identifier}"
            rank = row["SizeRank"].strip()
            region = (
                region_id, level, name, postal, state_fips, county_name, county_fips,
                name if level == "city" else clean(row.get("City")), zip_code,
                clean(row.get("Metro")), int(rank) if rank.isdecimal() else None, path.name,
            )
            if connection.execute("INSERT OR IGNORE INTO regions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", region).rowcount == 0:
                stats["duplicate_regions"] += 1
                continue
            if postal:
                states_seen.add(postal)
            observations = []
            for month in months:
                raw = row[month].strip()
                if not raw:
                    continue
                price = value_as_price(raw)
                if price is None:
                    stats["invalid_values"] += 1
                    continue
                observations.append((region_id, month, price))
            connection.executemany("INSERT INTO observations VALUES (?, ?, ?)", observations)
            stats["observations"] += len(observations)
        latest = connection.execute(
            "SELECT MAX(o.month) FROM observations o JOIN regions r USING(region_id) WHERE filename = ?",
            (path.name,),
        ).fetchone()[0]
        connection.execute("UPDATE sources SET effective_date = ? WHERE filename = ?", (latest, path.name))
    return {
        "filename": path.name, "sha256": checksum, "first_column_month": months[0],
        "last_column_month": months[-1], "effective_month": latest, "download_date": None,
        "month_columns": len(months), "metadata_columns": [c for c in columns if c not in months],
        "region_types": dict(types), "states": sorted(states_seen), **dict(stats),
    }


def build(raw_dir, output_dir):
    paths = sorted(p for p in raw_dir.glob("*.csv") if p.stem.endswith(MEASURE))
    if not paths:
        raise ValueError("No matching smoothed, seasonally adjusted Zillow ZHVI snapshots found")
    output_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output_dir) as temporary:
        staged = Path(temporary)
        connection = sqlite3.connect(staged / "market.sqlite3", autocommit=True)
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.executescript(SCHEMA)
            connection.execute("BEGIN")
            files = [load_file(connection, path) for path in paths]
            connection.execute("CREATE INDEX regions_geography ON regions(state, level, name)")
            latest_by_state = dict(connection.execute("""
                SELECT state, MAX(o.month)
                FROM regions r JOIN observations o USING(region_id)
                WHERE r.level = 'state' GROUP BY state
            """))
            connection.executemany("INSERT INTO coverage VALUES (?, ?, ?, ?, ?)", [
                (postal, fips, name, "Market data only" if latest else "Property-level data unavailable", latest)
                for postal, (fips, name) in STATES.items()
                for latest in [latest_by_state.get(postal)]
            ])
            coverage = [
                dict(zip(("state", "fips", "name", "status", "effective_month"), row, strict=True))
                for row in connection.execute("SELECT * FROM coverage ORDER BY name")
            ]
            connection.execute("COMMIT")
        finally:
            connection.close()
        (staged / "market-quality.json").write_text(json.dumps({
            "processed_at_utc": datetime.now(timezone.utc).isoformat(),
            "measure": "Zillow Home Value Index, regional typical home value in USD",
            "source": ZILLOW, "files": files, "coverage": coverage,
        }, indent=2) + "\n", encoding="utf-8")
        for filename in ("market.sqlite3", "market-quality.json"):
            (staged / filename).replace(output_dir / filename)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=ROOT / "data/raw/zillow")
    parser.add_argument("--output", type=Path, default=ROOT / "data/processed")
    args = parser.parse_args()
    if args.raw.resolve() == args.output.resolve() or args.raw.resolve() in args.output.resolve().parents:
        parser.error("Output must be outside the raw data directory")
    build(args.raw, args.output)
    print(f"Market data and quality report written to {args.output}")


if __name__ == "__main__":
    main()

