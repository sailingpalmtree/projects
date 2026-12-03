"""Geographic adapters. Source geometry is never presented as current conditions."""

from collections import defaultdict
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import re
import xml.etree.ElementTree as ET


DATA = Path(__file__).parent / "data/acadia_trails.geojson"


def distance_km(a, b):
    """Great-circle distance between GeoJSON [longitude, latitude] positions."""
    lon1, lat1, lon2, lat2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371.0088 * 2 * math.asin(min(1, math.sqrt(h)))


def segments(geometry):
    if geometry["type"] == "LineString":
        return [geometry["coordinates"]]
    if geometry["type"] == "MultiLineString":
        return geometry["coordinates"]
    raise ValueError("Only line geometry is supported")


def segment_distances(geometry):
    return [distance_km(a, b) for line in segments(geometry) for a, b in zip(line, line[1:])]


def summary(id, name, geometry, source="NPS trail snapshot"):
    points = [p for line in segments(geometry) for p in line]
    if not points:
        raise ValueError("A trail needs coordinates")
    return {
        "id": id, "name": name, "km": sum(segment_distances(geometry)),
        "parts": len(segments(geometry)), "source": source,
        "center": [sum(p[1] for p in points) / len(points), sum(p[0] for p in points) / len(points)],
        "bounds": [[min(p[1] for p in points), min(p[0] for p in points)],
                   [max(p[1] for p in points), max(p[0] for p in points)]],
    }


@lru_cache(maxsize=1)
def bundled_trails():
    data = json.loads(DATA.read_text())
    grouped = defaultdict(list)
    for feature in data["features"]:
        props = feature["properties"]
        name = (props.get("MAPLABEL") or props.get("TRLNAME") or "").strip()
        if name and feature.get("geometry"):
            grouped[name].extend(segments(feature["geometry"]))
    features, summaries = [], []
    for name, lines in sorted(grouped.items()):
        id = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        # Hash disambiguates names that normalize to the same slug.
        id += "-" + hashlib.sha256(name.encode()).hexdigest()[:6]
        geometry = {"type": "MultiLineString", "coordinates": lines}
        info = summary(id, name, geometry)
        summaries.append(info)
        features.append({"type": "Feature", "properties": info, "geometry": geometry})
    return {"type": "FeatureCollection", "features": features}, summaries, data["fieldwork_source"]


def parse_gpx(text):
    """Parse bounded GPX without external entities; preserve separate track segments."""
    if not isinstance(text, str) or len(text.encode()) > 1_000_000:
        raise ValueError("GPX must be smaller than 1 MB")
    if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
        raise ValueError("GPX document declarations and entities are not supported")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise ValueError("This file is not valid GPX/XML") from exc
    tag = lambda node: node.tag.rsplit("}", 1)[-1]
    if tag(root) != "gpx":
        raise ValueError("Expected a GPX document")
    lines, elevations, count = [], [], 0
    for container in root.iter():
        if tag(container) not in ("trkseg", "rte"):
            continue
        line, heights = [], []
        for point in container:
            if tag(point) not in ("trkpt", "rtept"):
                continue
            try:
                lat, lon = float(point.attrib["lat"]), float(point.attrib["lon"])
            except (KeyError, ValueError) as exc:
                raise ValueError("Each point needs numeric latitude and longitude") from exc
            if not (math.isfinite(lat) and math.isfinite(lon) and -90 <= lat <= 90 and -180 <= lon <= 180):
                raise ValueError("Coordinates are outside geographic bounds")
            line.append([lon, lat])
            height = next((e.text for e in point if tag(e) == "ele"), None)
            try:
                value = float(height) if height is not None else None
            except ValueError as exc:
                raise ValueError("Elevation must be numeric when present") from exc
            if value is not None and not math.isfinite(value):
                raise ValueError("Elevation must be finite")
            heights.append(value)
            count += 1
            if count > 20000:
                raise ValueError("Please import a GPX with at most 20,000 points")
        if len(line) >= 2:
            lines.append(line)
            elevations.append(heights)
    if not lines:
        raise ValueError("No track or route with at least two points was found")
    name = next((node.text for node in root.iter() if tag(node) == "name" and node.text), "Imported hike")[:100]
    geometry = {"type": "MultiLineString", "coordinates": lines}
    return name, geometry, elevations


def to_gpx(name, geometry):
    root = ET.Element("gpx", version="1.1", creator="Fieldwork", xmlns="http://www.topografix.com/GPX/1/1")
    track = ET.SubElement(root, "trk")
    ET.SubElement(track, "name").text = name
    for line in segments(geometry):
        segment = ET.SubElement(track, "trkseg")
        for lon, lat, *_ in line:
            ET.SubElement(segment, "trkpt", lat=str(lat), lon=str(lon))
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)
