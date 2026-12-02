"""Optional PostGIS parcel index for the historical property catalog."""
from contextlib import closing
import os
from pathlib import Path
import sqlite3

from fastapi import APIRouter, HTTPException, Query
from typing import Annotated

from backend.properties import CATALOG, sale

router = APIRouter(prefix="/api/v1", tags=["parcels"])


def sync(database_url, catalog: Path):
    import psycopg
    with closing(sqlite3.connect(catalog.resolve().as_uri() + "?mode=ro", uri=True)) as source:
        rows = list(source.execute("""
            SELECT county_fips, bbl, coordinate_source, longitude, latitude
            FROM records
            WHERE county_fips IS NOT NULL AND bbl IS NOT NULL
              AND longitude IS NOT NULL AND latitude IS NOT NULL
            GROUP BY county_fips, bbl, coordinate_source, longitude, latitude
            ORDER BY county_fips, bbl, MAX(sale_date)
        """))
    with psycopg.connect(database_url, connect_timeout=10) as destination, destination.cursor() as cursor:
        cursor.executemany("""
            INSERT INTO parcels (jurisdiction_fips, parcel_id, source_url, observed_at, point)
            VALUES (%s, %s, %s, CURRENT_DATE, ST_SetSRID(ST_MakePoint(%s,%s),4326)::geography)
            ON CONFLICT (jurisdiction_fips, parcel_id) DO UPDATE
            SET source_url=EXCLUDED.source_url, observed_at=EXCLUDED.observed_at, point=EXCLUDED.point
        """, [(fips, parcel, source if source.startswith("https://") else f"https://data.cityofnewyork.us/d/{source}", lon, lat)
              for fips, parcel, source, lon, lat in rows])
    return len(rows)


@router.get("/properties/{property_id}/nearby-parcels")
def nearby(property_id: str, radius_m: Annotated[int, Query(ge=100, le=5000)] = 1500):
    record = sale(property_id)
    if record["latitude"] is None or record["longitude"] is None or not record["county_fips"]:
        return {"items": [], "status": "coordinates_unavailable"}
    database_url = os.environ.get("ESTATEIQ_DATABASE_URL")
    if not database_url:
        return {"items": [], "status": "spatial_database_unconfigured"}
    import psycopg
    from psycopg.rows import dict_row
    try:
        with psycopg.connect(database_url, row_factory=dict_row, connect_timeout=5) as conn:
            rows = conn.execute("""
                WITH subject AS (SELECT ST_SetSRID(ST_MakePoint(%s,%s),4326)::geography AS point)
                SELECT p.parcel_id, p.jurisdiction_fips, ROUND(ST_Distance(p.point,s.point)::numeric,1) AS distance_m,
                       ST_X(p.point::geometry) AS longitude, ST_Y(p.point::geometry) AS latitude
                FROM parcels p CROSS JOIN subject s
                WHERE p.jurisdiction_fips=%s AND p.parcel_id<>%s AND ST_DWithin(p.point,s.point,%s)
                ORDER BY p.point <-> s.point, p.parcel_id LIMIT 25
            """, (record["longitude"], record["latitude"], record["county_fips"], record["bbl"], radius_m)).fetchall()
    except psycopg.Error as error:
        raise HTTPException(503, "The PostGIS parcel index is unavailable.") from error
    return {"items": rows, "status": "ok"}


if __name__ == "__main__":
    database_url = os.environ.get("ESTATEIQ_DATABASE_URL")
    if not database_url:
        raise SystemExit("Set ESTATEIQ_DATABASE_URL before syncing the parcel index.")
    print(f"Processed {sync(database_url, CATALOG):,} source parcel coordinates.")

