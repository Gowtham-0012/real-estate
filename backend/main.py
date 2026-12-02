"""EstateIQ market API backed by the preserved Zillow staging database."""
from contextlib import closing
from datetime import date
from decimal import Decimal
import os
from pathlib import Path
import sqlite3
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

from backend.valuation import estimate_cook, metrics
from jurisdiction.nyc import rate_rule

ROOT = Path(__file__).resolve().parents[1]
MARKET = Path(os.environ.get("ESTATEIQ_MARKET_DB", ROOT / "data/processed/market.sqlite3"))
SOURCE = "https://www.zillow.com/research/data/"
STAGING_ERROR = "The market database is unavailable."
api = FastAPI(title="EstateIQ", version="1.0")
PREFIX = "/api/v1"
Level = Literal["country", "state", "county", "city", "zip", "neighborhood", "msa"]
Postal = Annotated[str, Query(pattern=r"^[A-Z]{2}$")]
RegionID = Annotated[str, Field(pattern=r"^[a-z]+:[0-9]+$", max_length=35)]


def read(query, params=()):
    try:
        with closing(sqlite3.connect(MARKET.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute(query, params)]
    except sqlite3.Error as error:
        raise HTTPException(503, STAGING_ERROR) from error


def find_region(region_id):
    rows = read("SELECT * FROM regions WHERE region_id = ?", (region_id,))
    if not rows:
        raise HTTPException(404, "Market region not found.")
    return rows[0]


@api.get(PREFIX + "/health")
def health():
    read("SELECT 1 FROM coverage LIMIT 1")
    return {"status": "ok"}


@api.get(PREFIX + "/states")
@api.get(PREFIX + "/coverage")
def coverage():
    return read("""
        SELECT c.*, r.region_id, o.typical_home_value
        FROM coverage c
        LEFT JOIN regions r ON r.state = c.state AND r.level = 'state'
        LEFT JOIN observations o ON o.region_id = r.region_id AND o.month = c.latest_market_month
        ORDER BY c.name
    """)


@api.get(PREFIX + "/regions")
def regions(
    level: Level | None = None,
    state: Postal | None = None,
    county: Annotated[str | None, Query(max_length=100)] = None,
    city: Annotated[str | None, Query(max_length=100)] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 150,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
):
    clauses, values = [], []
    for column, value in (("level", level), ("state", state), ("county_name", county), ("city", city)):
        if value:
            clauses.append(f"{column} = ?")
            values.append(value)
    if q and q.strip():
        clauses.append("instr(lower(name), lower(?)) > 0")
        values.append(q.strip())
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = read(f"""
        SELECT region_id, name, level, state, county_name, county_fips, city, zip
        FROM regions {where} ORDER BY size_rank IS NULL, size_rank, name, region_id
        LIMIT ? OFFSET ?
    """, (*values, limit + 1, offset))
    return {"items": rows[:limit], "next_offset": offset + limit if len(rows) > limit else None}


@api.get(PREFIX + "/counties")
def counties(state: Postal, q: Annotated[str | None, Query(max_length=100)] = None):
    return regions(level="county", state=state, q=q, limit=500, offset=0)


@api.get(PREFIX + "/cities")
def cities(state: Postal, q: Annotated[str | None, Query(max_length=100)] = None):
    return regions(level="city", state=state, q=q, limit=500, offset=0)


@api.get(PREFIX + "/zipcodes")
def zipcodes(state: Postal, q: Annotated[str | None, Query(max_length=100)] = None):
    return regions(level="zip", state=state, q=q, limit=500, offset=0)


@api.get(PREFIX + "/market-trends/{region_id}")
def trends(region_id: str):
    if len(region_id) == 2 and region_id.isascii() and region_id.isalpha():
        rows = read("SELECT region_id FROM regions WHERE level = 'state' AND state = ?", (region_id.upper(),))
        if not rows:
            raise HTTPException(404, "State market not found.")
        region_id = rows[0]["region_id"]
    region = find_region(region_id)
    history = read("SELECT month, typical_home_value FROM observations WHERE region_id = ? ORDER BY month", (region_id,))
    latest = history[-1] if history else None
    changes = {"month_change_pct": None, "year_change_pct": None}
    if latest:
        ordinal = date.fromisoformat(latest["month"])
        months = {row["month"][:7]: row["typical_home_value"] for row in history}
        for field, difference in (("month_change_pct", 1), ("year_change_pct", 12)):
            year, month = divmod(ordinal.year * 12 + ordinal.month - 1 - difference, 12)
            earlier = months.get(f"{year:04d}-{month + 1:02d}")
            if earlier:
                changes[field] = (latest["typical_home_value"] / earlier - 1) * 100
    return {"region": region, "history": history, "latest": latest, **changes, "source_url": SOURCE}


@api.get(PREFIX + "/market-trends")
def national():
    rows = read("SELECT region_id FROM regions WHERE level = 'country' ORDER BY region_id LIMIT 1")
    if not rows:
        raise HTTPException(404, "National market series not found.")
    return trends(rows[0]["region_id"])


class ValuationRequest(BaseModel):
    region_id: RegionID
    property_type: Literal["single_family", "condo", "townhouse", "multifamily", "land"]
    bedrooms: int = Field(ge=0, le=30)
    bathrooms: float = Field(ge=0, le=30, allow_inf_nan=False)
    living_area: int = Field(ge=0, le=1000000)
    lot_area: int | None = Field(default=None, gt=0, le=1000000000)
    year_built: int | None = Field(default=None, ge=1600, le=date.today().year)
    valuation_date: date | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90, allow_inf_nan=False)
    longitude: float | None = Field(default=None, ge=-180, le=180, allow_inf_nan=False)


@api.post(PREFIX + "/valuations")
def estimate(subject: ValuationRequest):
    if subject.property_type != "land" and subject.living_area == 0:
        raise HTTPException(422, "Living area must be greater than zero for an improved property.")
    regional = trends(subject.region_id)
    result, limitation = estimate_cook(subject, regional["region"])
    if result:
        return {**result, "region": regional["region"]}
    return {
        "status": "insufficient_data",
        "message": limitation,
        "region": regional["region"],
        "regional_typical_home_value": regional["latest"],
        "source_url": SOURCE,
    }


@api.post(PREFIX + "/valuations/report", responses={200: {"content": {"application/pdf": {}}}})
def download_report(subject: ValuationRequest):
    result = estimate(subject)
    if result["status"] != "estimated":
        raise HTTPException(422, result["message"])
    from backend.pdf import valuation_pdf
    return valuation_pdf(subject, result)


@api.get(PREFIX + "/jurisdictions/{state}/{county_fips}")
def jurisdiction(
    state: str,
    county_fips: str,
    fiscal_year: Annotated[str | None, Query(pattern=r"^[0-9]{4}/[0-9]{4}$")] = None,
    property_class: Literal["1", "2", "3", "4"] | None = None,
    taxable_assessed: Annotated[Decimal | None, Query(ge=0, le=1_000_000_000)] = None,
):
    rows = read("SELECT county_fips, name FROM regions WHERE level = 'county' AND state = ? AND county_fips = ?", (state.upper(), county_fips))
    if not rows:
        raise HTTPException(404, "County market not found.")
    return {**rows[0], **rate_rule(state.upper(), county_fips, fiscal_year, property_class, taxable_assessed)}


@api.get(PREFIX + "/model-metrics")
def model_metrics():
    return metrics()


from backend.properties import router as properties_router
api.include_router(properties_router)

from backend.accounts import router as accounts_router
api.include_router(accounts_router)

from backend.spatial import router as spatial_router
api.include_router(spatial_router)
