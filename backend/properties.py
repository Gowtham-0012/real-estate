"""Historical closed-sale exploration and explicitly unqualified sale candidates."""
from contextlib import closing
from datetime import date
import math
import os
from pathlib import Path
import sqlite3
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/v1", tags=["historical sales"])
ROOT = Path(__file__).resolve().parents[1]
SALES = Path(os.environ.get("ESTATEIQ_SALES_DB", ROOT / "data/processed/nyc-sales.sqlite3"))
CATALOG = Path(os.environ.get("ESTATEIQ_CATALOG_DB", ROOT / "data/processed/property-catalog.sqlite3"))
SOURCE = "https://data.cityofnewyork.us/d/usep-8jbt"
STATE_SOURCES = {"NY": SOURCE, "CT": "https://data.ct.gov/d/5mzw-sjtu", "IL": "https://datacatalog.cookcountyil.gov/d/5pge-nu6u"}
SELECT = """
SELECT s.*, p.latitude, p.longitude, p.floors, p.source AS coordinate_source,
       a.year AS assessment_year, a.land_assessed, a.total_assessed, a.taxable_assessed,
       CASE WHEN a.total_assessed >= a.land_assessed
         THEN a.total_assessed - a.land_assessed END AS assessed_improvement_difference,
       a.source AS assessment_source, 'NY' AS state,
       'https://data.cityofnewyork.us/d/usep-8jbt' AS source_url,
       NULL AS bedrooms, NULL AS bathrooms
FROM sales s LEFT JOIN parcels p USING(bbl)
LEFT JOIN assessments a ON a.bbl = s.bbl AND a.year = (SELECT MAX(year) FROM assessments WHERE bbl = s.bbl)
"""


def selection():
    return "SELECT s.* FROM records s" if CATALOG.is_file() else SELECT


def query(sql, params=()):
    database = CATALOG if CATALOG.is_file() else SALES
    if not database.is_file():
        raise HTTPException(503, "Historical property sales have not been loaded.")
    try:
        with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute(sql, params)]
    except sqlite3.Error as error:
        raise HTTPException(503, "Historical property data is unavailable.") from error


def sale(property_id):
    rows = query(selection() + " WHERE s.id = ?", (property_id,))
    if not rows:
        raise HTTPException(404, "Historical sale record not found.")
    return rows[0]


@router.get("/properties/search")
def search(
    state: Annotated[str, Query(pattern=r"^[A-Z]{2}$")] = "NY",
    q: Annotated[str, Query(max_length=100)] = "",
    zip_code: Annotated[str | None, Query(pattern=r"^[0-9]{5}$")] = None,
    min_price: Annotated[int | None, Query(ge=1)] = None,
    max_price: Annotated[int | None, Query(ge=1)] = None,
    single_family: bool = False,
    min_bedrooms: Annotated[int | None, Query(ge=0, le=30)] = None,
    min_bathrooms: Annotated[float | None, Query(ge=0, le=30)] = None,
    offset: Annotated[int, Query(ge=0, le=50000)] = 0,
    limit: Annotated[int, Query(ge=1, le=50)] = 12,
):
    if min_price is not None and max_price is not None and min_price > max_price:
        raise HTTPException(422, "Minimum sale price must not exceed maximum sale price.")
    catalog = CATALOG.is_file()
    if state not in STATE_SOURCES or (not catalog and state != "NY"):
        return {"items": [], "next_offset": None, "status": "no_property_source", "source_url": None}
    if not catalog and (min_bedrooms is not None or min_bathrooms is not None):
        return {"items": [], "next_offset": None, "status": "source_reported_sales", "source_url": SOURCE}
    conditions, params = (["s.state = ?"], [state]) if catalog else (["1=1"], [])
    for condition, value in (("s.zip = ?", zip_code), ("s.sale_price >= ?", min_price), ("s.sale_price <= ?", max_price)):
        if value is not None:
            conditions.append(condition)
            params.append(value)
    if single_family:
        conditions.append("s.single_family = 1" if catalog else "s.building_class GLOB 'A[0-9]'")
    for condition, value in (("s.bedrooms >= ?", min_bedrooms), ("s.bathrooms >= ?", min_bathrooms)):
        if value is not None:
            conditions.append(condition)
            params.append(value)
    if q.strip():
        conditions.append("(instr(lower(s.address),lower(?)) > 0 OR instr(lower(s.neighborhood),lower(?)) > 0 OR s.bbl = ?)")
        params.extend([q.strip()] * 3)
    rows = query(selection() + f" WHERE {' AND '.join(conditions)} ORDER BY s.sale_date DESC, s.id LIMIT ? OFFSET ?", (*params, limit + 1, offset))
    return {"items": rows[:limit], "next_offset": offset + limit if len(rows) > limit else None,
            "status": "source_reported_sales", "source_url": STATE_SOURCES[state]}


class CompareRequest(BaseModel):
    ids: list[Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]] = Field(min_length=2, max_length=4)


@router.post("/properties/compare")
def compare(body: CompareRequest):
    ids = list(dict.fromkeys(body.ids))
    if len(ids) != len(body.ids):
        raise HTTPException(422, "Select distinct historical sale records.")
    return {"items": [sale(identity) for identity in ids], "source_url": SOURCE}


@router.get("/properties/{property_id}")
def details(property_id: str):
    row = sale(property_id)
    if not row["bbl"]:
        history = [{key: row[key] for key in ("id", "sale_date", "sale_price")}]
    elif CATALOG.is_file():
        history = query(
            "SELECT id, sale_date, sale_price FROM records WHERE state=? AND bbl=? AND unit IS ? ORDER BY sale_date DESC",
            (row["state"], row["bbl"], row["unit"]),
        )
    else:
        history = query("SELECT id, sale_date, sale_price FROM sales WHERE bbl=? AND unit IS ? ORDER BY sale_date DESC",
                        (row["bbl"], row["unit"]))
    return {"sale": row, "history": history, "source_url": row["source_url"]}


@router.get("/comparables/{property_id}")
def comparables(property_id: str):
    subject = sale(property_id)
    if subject["state"] != "NY" or not all(subject[k] for k in ("zip", "building_class", "gross_sqft")):
        return {"items": [], "status": "insufficient_features", "source_url": SOURCE}
    scope = "s.state = 'NY' AND " if CATALOG.is_file() else ""
    rows = query(selection() + f"""
        WHERE {scope}s.zip = ? AND s.building_class = ? AND s.bbl <> ? AND s.sale_date < ?
          AND s.gross_sqft BETWEEN ? AND ?
          AND julianday(?) - julianday(s.sale_date) <= 365
        ORDER BY s.sale_date DESC LIMIT 1000
    """, (subject["zip"], subject["building_class"], subject["bbl"], subject["sale_date"],
          subject["gross_sqft"] * .6, subject["gross_sqft"] * 1.4, subject["sale_date"]))
    scored = []
    for row in rows:
        age = query_date(subject["sale_date"]) - query_date(row["sale_date"])
        score = 1 - .7 * abs(row["gross_sqft"] / subject["gross_sqft"] - 1) - .3 * age / 365
        distance = None
        if subject["latitude"] is not None and row["latitude"] is not None:
            a = math.sin(math.radians(row["latitude"] - subject["latitude"]) / 2) ** 2
            a += math.cos(math.radians(subject["latitude"])) * math.cos(math.radians(row["latitude"])) * math.sin(math.radians(row["longitude"] - subject["longitude"]) / 2) ** 2
            distance = round(6371 * 2 * math.asin(min(1, math.sqrt(a))), 2)
        scored.append({**row, "similarity_score": round(score, 4), "distance_km": distance,
                       "adjusted_value": None, "reason": "Same ZIP and building class, similar reported gross area and earlier sale date."})
    ranked = sorted(scored, key=lambda row: (-row["similarity_score"], row["id"]))
    return {"items": ranked[:6], "status": "unqualified_candidates", "source_url": SOURCE}


def query_date(value):
    return date.fromisoformat(value).toordinal()

