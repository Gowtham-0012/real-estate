"""Check Cook County coordinates against the official Census 2020 polygon."""
from functools import lru_cache
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BOUNDARY = Path(os.environ.get("ESTATEIQ_COOK_BOUNDARY", ROOT / "frontend/public/cook-county.geojson"))


@lru_cache(maxsize=1)
def polygons():
    feature = json.loads(BOUNDARY.read_text(encoding="utf-8-sig"))["features"][0]
    if feature["properties"]["GEOID"] != "17031":
        raise ValueError("Unexpected Cook County geography")
    shape = feature["geometry"]
    if shape["type"] == "Polygon":
        return [shape["coordinates"]]
    if shape["type"] == "MultiPolygon":
        return shape["coordinates"]
    raise ValueError("Expected county polygon geometry")


def inside_ring(x, y, ring):
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        if (y1 > y) != (y2 > y) and x < x1 + (x2 - x1) * (y - y1) / (y2 - y1):
            inside = not inside
    return inside


def contains(latitude, longitude):
    return any(inside_ring(longitude, latitude, polygon[0]) and
               not any(inside_ring(longitude, latitude, hole) for hole in polygon[1:])
               for polygon in polygons())

