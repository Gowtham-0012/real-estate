"""Convert the official Census cartographic state KML to browser GeoJSON."""
import argparse
import json
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from pipelines.market import STATES

NS = {"k": "http://www.opengis.net/kml/2.2"}


def convert(archive):
    with ZipFile(archive) as source:
        kml = next(name for name in source.namelist() if name.endswith(".kml"))
        root = ET.fromstring(source.read(kml))
    features = []
    for mark in root.findall(".//k:Placemark", NS):
        data = {field.attrib["name"]: field.text for field in mark.findall(".//k:SimpleData", NS)}
        state = data.get("STUSPS")
        if state not in STATES:
            continue
        polygons = []
        for shape in mark.findall(".//k:Polygon", NS):
            rings = []
            for coords in shape.findall(".//k:coordinates", NS):
                rings.append([[round(float(axis), 6) for axis in pair.split(",")[:2]] for pair in coords.text.split()])
            if rings:
                polygons.append(rings)
        if polygons:
            features.append({
                "type": "Feature", "properties": {"state": state, "name": data["NAME"], "state_fips": data["STATEFP"]},
                "geometry": {"type": "MultiPolygon", "coordinates": polygons},
            })
    if {feature["properties"]["state"] for feature in features} != set(STATES):
        raise ValueError("The Census archive must cover 50 states and DC.")
    return {"type": "FeatureCollection", "features": features}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(convert(args.archive), separators=(",", ":")), encoding="utf-8")

