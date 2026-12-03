"""Refresh the attributed NPS snapshot. Run from the repository root."""

import datetime as dt
import json
from pathlib import Path
import urllib.parse
import urllib.request


ROOT = Path(__file__).resolve().parents[1]
SERVICE = (
    "https://mapservices.nps.gov/arcgis/rest/services/"
    "NationalDatasets/NPS_Public_Trails_Geographic/FeatureServer/0"
)


def main():
    params = urllib.parse.urlencode({
        "where": "UNITCODE='ACAD' AND PUBLICDISPLAY='Public Map Display'",
        "outFields": "TRLNAME,MAPLABEL,TRLSTATUS,TRLUSE,SEASONAL,SEASDESC,ACCESSNOTES,EDITDATE",
        "outSR": "4326",
        "returnZ": "false",
        "f": "geojson",
        "resultRecordCount": 2000,
    })
    with urllib.request.urlopen(SERVICE + "/query?" + params, timeout=90) as response:
        data = json.load(response)
    if data.get("type") != "FeatureCollection" or not data.get("features"):
        raise RuntimeError("NPS returned no trail data; existing snapshot was not changed")
    if data.get("exceededTransferLimit") or data.get("properties", {}).get("exceededTransferLimit"):
        raise RuntimeError("NPS response was truncated; add pagination before updating")
    data["fieldwork_source"] = {
        "name": "National Park Service, Public Trails Geographic",
        "url": SERVICE,
        "retrieved_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "notice": (
            "Public NPS GIS snapshot, not current trail conditions or a navigation product. "
            "A named trail can contain multiple disconnected segments. "
            "Map lengths are calculated from supplied geometry, not official hike mileages."
        ),
    }
    names = sorted({f["properties"].get("MAPLABEL", "").strip() for f in data["features"] if f["properties"].get("MAPLABEL", "").strip()})
    if len(names) < 100 or "Jordan Pond Path" not in names:
        raise RuntimeError("Expected Acadia map labels are missing; existing snapshot was not changed")
    (ROOT / "data").mkdir(exist_ok=True)
    temporary = ROOT / "data/acadia_trails.tmp"
    temporary.write_text(json.dumps(data, separators=(",", ":")))
    temporary.replace(ROOT / "data/acadia_trails.geojson")
    print(f"Saved {len(data['features'])} features and {len(names)} named trails.")
    print("\n".join(n for n in names if any(s in n.lower() for s in ("jordan", "ocean", "bubble", "cadillac"))))


if __name__ == "__main__":
    main()
