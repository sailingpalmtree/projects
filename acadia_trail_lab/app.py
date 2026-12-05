"""Local-only HTTP application with no runtime Python dependencies."""

import argparse
import datetime as dt
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import re
import signal
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from .curriculum import BY_ID, CPP_CONTEXT, PY_CONTEXT, SANDBOX, public_lessons
from .geo import bundled_trails, parse_gpx, segment_distances, summary, to_gpx
from .runner import ID, MAX_CODE, atomic_json
from .store import Store, now
from . import tutor


STATIC = Path(__file__).parent / "static"


class Application:
    def __init__(self, data_dir, jobs_dir):
        self.store = Store(Path(data_dir) / "fieldwork.sqlite3")
        self.jobs = Path(jobs_dir)
        self.run_lock = threading.Lock()
        self.weather_lock = threading.Lock()

    def trails(self):
        features, summaries, source = bundled_trails()
        imported = self.store.routes()
        return (
            {"type": "FeatureCollection", "features": features["features"] + imported},
            summaries + [item["properties"] for item in imported], source,
        )

    def feature(self, id):
        return next((f for f in self.trails()[0]["features"] if f["properties"]["id"] == id), None)

    def runner_ready(self):
        try:
            heartbeat = json.loads((self.jobs / "heartbeat.json").read_text())
            return time.time() - heartbeat["time"] < 60
        except (OSError, ValueError, KeyError):
            return False

    def bootstrap(self):
        _, trails, source = self.trails()
        return {
            "lessons": public_lessons(), "sandbox": {k: v for k, v in SANDBOX.items() if k != "solution"},
            "work": self.store.all_work(), "trails": trails,
            "source": source, "preferences": self.store.setting("preferences", {}),
            "recommendations": self.store.setting("recommendations"),
            "journal": self.store.journal(), "runner_ready": self.runner_ready(),
            "ai_available": tutor.available(),
            "feedback_to": os.environ.get("FIELDWORK_FEEDBACK_TO", "").strip(),
            "supplied": {"cpp": CPP_CONTEXT.strip(), "python": PY_CONTEXT.strip()},
        }

    def run(self, body):
        lesson, language, code = validate_code(body)
        if not self.runner_ready():
            raise ValueError("The isolated runner is not ready. Start both services with Docker Compose and retry.")
        feature = self.feature(body.get("trail_id"))
        values = segment_distances(feature["geometry"]) if feature else []
        live = {"catalog": [{"name": t["name"], "km": t["km"]} for t in self.trails()[1]],
                "selected_name": feature["properties"]["name"] if feature else "My Acadia hike",
                "elevations": [10, 30, 20, 35], "elevation_source": "Labeled practice readings",
                "rain": [80, 60, 20, 10], "rain_source": "Labeled practice forecast"}
        if feature:
            height_parts = feature["properties"].get("elevations", [])
            if height_parts and all(v is not None for part in height_parts for v in part):
                # Keep separate GPX segments separate; the runner sums per-part ascent.
                live["elevation_parts"] = height_parts
                live["elevation_source"] = "Your imported GPX elevations"
            lat, lon = feature["properties"]["center"]
            cached = self.store.setting(f"weather:{round(lat, 3)}:{round(lon, 3)}")
            if cached and time.time() - cached["cached_at"] < 900:
                from zoneinfo import ZoneInfo
                current = dt.datetime.now(ZoneInfo("America/New_York")).isoformat(timespec="minutes")
                hourly = cached["data"]["hourly"]
                pairs = [(t, int(p)) for t, p in zip(hourly["time"], hourly["precipitation_probability"])
                         if t >= current and isinstance(p, (float, int)) and math.isfinite(p) and 0 <= p <= 100][:24]
                if pairs:
                    live["rain"] = [p for _, p in pairs]
                    live["rain_times"] = [t for t, _ in pairs]
                    live["rain_source"] = "Latest loaded Open-Meteo forecast · Eastern Time"
        id = uuid.uuid4().hex
        with self.run_lock:
            if len(list((self.jobs / "in").glob("*.json"))) >= 4:
                raise ValueError("A few experiments are already queued. Please wait or stop your current run.")
            self.store.save_draft(lesson, language, code)
            with self.store.connect() as db:
                db.execute("INSERT INTO runs(id,lesson,language,code,created_at) VALUES(?,?,?,?,?)",
                           (id, lesson, language, code, now()))
            atomic_json(self.jobs / "in" / f"{id}.json", {
                "lesson": lesson, "language": language, "code": code, "segments": values[:20000],
                "live": live,
            })
        return {"id": id, "status": "queued"}

    def result(self, id):
        if not ID.fullmatch(id):
            raise ValueError("Invalid run")
        with self.store.connect() as db:
            row = db.execute("SELECT result,created_at FROM runs WHERE id=?", (id,)).fetchone()
        if not row:
            raise ValueError("Run not found")
        if row["result"]:
            return json.loads(row["result"])
        path = self.jobs / "out" / f"{id}.json"
        if path.exists():
            if path.stat().st_size > 200000:
                raise ValueError("Runner output was oversized")
            return self.store.finalize(id, json.loads(path.read_text()))
        age = (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(row["created_at"])).total_seconds()
        if age > 150:
            # A delayed result must not complete a job that was already abandoned.
            (self.jobs / "cancel" / id).touch()
            return self.store.finalize(id, {"status": "timeout", "cases": [], "output": "The runner did not respond. Retry after checking Docker Compose logs."})
        return {"status": "running"}

    def weather(self, trail_id):
        feature = self.feature(trail_id)
        if not feature:
            raise ValueError("Select a known trail first")
        lat, lon = feature["properties"]["center"]
        key = f"weather:{round(lat, 3)}:{round(lon, 3)}"
        cached = self.store.setting(key)
        if cached and time.time() - cached["cached_at"] < 900:
            return {**cached, "stale": False}
        with self.weather_lock:
            # Cache is checked again after waiting for an in-flight request.
            cached = self.store.setting(key)
            if cached and time.time() - cached["cached_at"] < 900:
                return {**cached, "stale": False}
            query = urllib.parse.urlencode({
                "latitude": lat, "longitude": lon, "timezone": "America/New_York",
                "hourly": "temperature_2m,precipitation_probability,wind_speed_10m",
                "forecast_days": 3, "temperature_unit": "fahrenheit", "wind_speed_unit": "mph",
            })
            request = urllib.request.Request(
                "https://api.open-meteo.com/v1/forecast?" + query,
                headers={"User-Agent": "Fieldwork-Acadia-Learning-App/1.0"},
            )
            try:
                with urllib.request.urlopen(request, timeout=12) as response:
                    data = json.load(response)
                if "hourly" not in data:
                    raise ValueError("Missing hourly forecast")
                result = {"data": data, "cached_at": time.time(), "retrieved_at": now(),
                          "location": [lat, lon], "source": "Open-Meteo"}
                self.store.set_setting(key, result)
                return {**result, "stale": False}
            except (OSError, ValueError, urllib.error.URLError):
                if cached:
                    return {**cached, "stale": True}
                return {"error": "Weather is unavailable. Your code, map geometry, and saved work still work offline.",
                        "unavailable": True}

    def post(self, path, body):
        if path == "/api/draft":
            lesson, language, code = validate_code(body)
            self.store.save_draft(lesson, language, code)
            return {"saved_at": now()}
        if path == "/api/run":
            return self.run(body)
        if path == "/api/preferences":
            preferences = {key: body[key] for key in ("lesson", "language", "trail", "view") if key in body}
            if any(not isinstance(value, str) or len(value) > 200 for value in preferences.values()):
                raise ValueError("Invalid preferences")
            self.store.set_setting("preferences", preferences)
            return {"saved": True}
        if path == "/api/recommendations":
            id = body.get("run")
            if id is None:
                self.store.set_setting("recommendations", None)
                return {"names": None}
            if not isinstance(id, str) or not ID.fullmatch(id):
                raise ValueError("Select a checked trail-finder run")
            with self.store.connect() as db:
                row = db.execute("SELECT lesson,language FROM runs WHERE id=?", (id,)).fetchone()
            result = self.result(id)
            if not row or row["lesson"] != "my-trail-finder" or result.get("status") != "passed":
                raise ValueError("Only a passing trail-finder run can be published")
            names = result.get("feature_preview", {}).get("value")
            if not isinstance(names, list) or any(not isinstance(name, str) for name in names):
                raise ValueError("This run did not return trail names")
            saved = {"names": names, "language": row["language"], "published_at": now()}
            self.store.set_setting("recommendations", saved)
            return saved
        if path == "/api/reflection":
            lesson, language, _ = validate_code({**body, "code": ""})
            value = body.get("reflection")
            if value not in ("practicing", "independent", "transferred"):
                raise ValueError("Unknown reflection")
            with self.store.connect() as db:
                db.execute("UPDATE work SET reflection=? WHERE lesson=? AND language=?", (value, lesson, language))
            return {"saved": True}
        if path == "/api/tutor":
            lesson, language, code = validate_code(body)
            message = text_field(body, "message", 3000, default="Give me a small hint.")
            kind = body.get("kind", "question")
            if kind not in ("question", "hint", "solution"):
                raise ValueError("Unknown tutor mode")
            history = self.store.chat(lesson, language)
            with self.store.connect() as db:
                run = db.execute("SELECT result,code FROM runs WHERE lesson=? AND language=? AND result IS NOT NULL ORDER BY created_at DESC LIMIT 1",
                                 (lesson, language)).fetchone()
            try:
                level = max(0, min(int(body.get("hint_level", 0)), 2))
            except (ValueError, TypeError):
                raise ValueError("Invalid hint level")
            last_result = {**json.loads(run["result"]), "matches_current_draft": run["code"] == code} if run else None
            result = tutor.reply(lesson, language, code, message, kind, level,
                                 body.get("cloud_consent") is True, history, last_result)
            self.store.guided(lesson, language, code)
            self.store.add_chat(lesson, language, "user", message)
            self.store.add_chat(lesson, language, "assistant", result["text"], result["mode"])
            return result
        if path == "/api/journal":
            id = body.get("id") or uuid.uuid4().hex
            if not ID.fullmatch(id):
                raise ValueError("Invalid journal entry")
            date = text_field(body, "date", 10, default=dt.date.today().isoformat())
            try:
                dt.date.fromisoformat(date)
            except ValueError as exc:
                raise ValueError("Use a valid date") from exc
            trail_id = body.get("trail_id")
            if trail_id and not self.feature(trail_id):
                raise ValueError("Unknown trail")
            entry = {"id": id, "title": text_field(body, "title", 120, default="A day outside"),
                     "date": date, "trail_id": trail_id,
                     "notes": text_field(body, "notes", 12000, default=""),
                     "packing": text_field(body, "packing", 6000, default=""),
                     "updated_at": now()}
            with self.store.connect() as db:
                db.execute("INSERT OR REPLACE INTO journal VALUES(?,?,?)", (id, json.dumps(entry), now()))
            return entry
        if path == "/api/import":
            name, geometry, elevations = parse_gpx(body.get("gpx"))
            id = uuid.uuid4().hex
            props = summary(id, name, geometry, "Your GPX · stored only here")
            props["elevations"] = elevations
            feature = {"type": "Feature", "properties": props, "geometry": geometry}
            with self.store.connect() as db:
                db.execute("INSERT INTO routes VALUES(?,?)", (id, json.dumps(feature)))
            return {"trail": props}
        if path == "/api/restore":
            backup = body.get("backup")
            if not isinstance(backup, dict) or backup.get("format") != "fieldwork-backup-v1":
                raise ValueError("This is not a Fieldwork backup")
            self.restore_backup(backup)
            return {"restored": True}
        match = re.fullmatch(r"/api/jobs/([a-f0-9]{32})/cancel", path)
        if match:
            with self.store.connect() as db:
                found = db.execute("SELECT id FROM runs WHERE id=?", (match[1],)).fetchone()
            if not found:
                raise ValueError("Run not found")
            (self.jobs / "cancel" / match[1]).touch()
            return {"cancelled": True}
        raise ValueError("Unknown action")

    def restore_backup(self, backup):
        work, journal, routes = (backup.get(k, []) for k in ("work", "journal", "routes"))
        if not all(isinstance(rows, list) and len(rows) <= 5000 for rows in (work, journal, routes)):
            raise ValueError("Invalid backup collections")
        # Preserve the learner's history, but label imported checkpoints as restored
        # rather than pretending checks have executed on this installation.
        for row in work:
            if not isinstance(row, dict):
                raise ValueError("Invalid work entry")
            validate_code({"lesson": row.get("lesson"), "language": row.get("language"), "code": row.get("code")})
            if row.get("checkpoint") is not None:
                validate_code({**row, "code": row["checkpoint"]})
            if row.get("completed_at"):
                dt.datetime.fromisoformat(row["completed_at"])
                if not row.get("checkpoint"):
                    raise ValueError("Completed work needs a checkpoint")
            if row.get("reflection", "practicing") not in ("practicing", "independent", "transferred"):
                raise ValueError("Invalid reflection")
        for entry in journal:
            if not isinstance(entry, dict) or not ID.fullmatch(str(entry.get("id", ""))):
                raise ValueError("Invalid journal entry in backup")
            for field, limit in (("title", 120), ("notes", 12000), ("packing", 6000), ("date", 10)):
                text_field(entry, field, limit)
            dt.date.fromisoformat(entry["date"])
        for feature in routes:
            props = feature.get("properties", {})
            if not ID.fullmatch(str(props.get("id", ""))):
                raise ValueError("Invalid imported route")
            # Round-trip through the bounded GPX parser to validate all coordinates.
            _, geometry, _ = parse_gpx(to_gpx(str(props.get("name", "Imported hike"))[:100], feature["geometry"]).decode())
            elevations = props.get("elevations")
            if elevations is not None:
                lines = geometry["coordinates"]
                if (not isinstance(elevations, list) or len(elevations) != len(lines)
                    or any(not isinstance(part, list) or len(part) != len(line) for part, line in zip(elevations, lines))
                    or any(v is not None and (not isinstance(v, (int, float)) or not math.isfinite(v))
                           for part in elevations for v in part)):
                    raise ValueError("Invalid elevation readings in backup")
            feature["geometry"] = geometry
            feature["properties"] = summary(props["id"], str(props.get("name", "Imported hike"))[:100], geometry, "Your GPX · restored")
            if elevations is not None:
                feature["properties"]["elevations"] = elevations
        with self.store.connect() as db:
            for row in work:
                # Merge without replacing an existing draft or working checkpoint.
                db.execute("""INSERT INTO work
                    (lesson,language,code,checkpoint,completed_at,guided,reflection,updated_at,restored)
                    VALUES(?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(lesson,language) DO UPDATE SET
                        checkpoint=COALESCE(work.checkpoint,excluded.checkpoint),
                        completed_at=COALESCE(work.completed_at,excluded.completed_at),
                        reflection=CASE WHEN work.checkpoint IS NULL AND excluded.checkpoint IS NOT NULL
                            THEN excluded.reflection ELSE work.reflection END,
                        guided=MAX(work.guided,excluded.guided),
                        restored=CASE WHEN work.checkpoint IS NULL AND excluded.checkpoint IS NOT NULL
                            THEN 1 ELSE work.restored END""",
                           (row["lesson"], row["language"], row["code"], row.get("checkpoint"),
                            row.get("completed_at"), int(bool(row.get("guided"))),
                            row.get("reflection", "practicing"), now(), 1))
            for entry in journal:
                db.execute("INSERT OR IGNORE INTO journal VALUES(?,?,?)", (entry["id"], json.dumps(entry), now()))
            for feature in routes:
                db.execute("INSERT OR IGNORE INTO routes VALUES(?,?)", (feature["properties"]["id"], json.dumps(feature)))


def text_field(body, name, limit, default=None):
    value = body.get(name, default)
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError(f"{name} must be text of at most {limit} characters")
    return value


def validate_code(body):
    lesson, language = body.get("lesson"), body.get("language")
    if lesson not in BY_ID or language not in ("cpp", "python"):
        raise ValueError("Unknown lesson or language")
    code = text_field(body, "code", MAX_CODE)
    if len(code.encode()) > MAX_CODE:
        raise ValueError("Code must be at most 30 KB")
    return lesson, language, code


class Handler(BaseHTTPRequestHandler):
    server_version = "Fieldwork/1.0"

    @property
    def app(self):
        return self.server.application

    def log_message(self, format, *args):
        # Do not log code, chat text, route coordinates, or journal contents.
        super().log_message(format, *args)

    def trusted_host(self):
        hostname = urllib.parse.urlsplit("//" + self.headers.get("Host", "")).hostname
        return hostname in ("localhost", "127.0.0.1", "::1")

    def send(self, data, status=200, content_type="application/json; charset=utf-8", download=None):
        if isinstance(data, (dict, list)):
            data = json.dumps(data, allow_nan=False).encode()
        elif isinstance(data, str):
            data = data.encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store" if "json" in content_type else "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https://tile.openstreetmap.org; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        if download:
            self.send_header("Content-Disposition", f'attachment; filename="{download}"')
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        if not self.trusted_host():
            return self.send({"error": "This app is available through localhost only."}, 403)
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        try:
            if path == "/api/health":
                return self.send({"ok": True, "runner_ready": self.app.runner_ready()})
            if path == "/api/bootstrap":
                return self.send(self.app.bootstrap())
            if path == "/api/trails":
                return self.send(self.app.trails()[0])
            if path == "/api/weather":
                return self.send(self.app.weather(urllib.parse.parse_qs(parsed.query).get("trail", [""])[0]))
            if path == "/api/export":
                return self.send(self.app.store.export(), download="fieldwork-backup.json")
            match = re.fullmatch(r"/api/jobs/([a-f0-9]{32})", path)
            if match:
                return self.send(self.app.result(match[1]))
            match = re.fullmatch(r"/api/chat/([a-z-]+)/(cpp|python)", path)
            if match and match[1] in BY_ID:
                return self.send(self.app.store.chat(match[1], match[2]))
            match = re.fullmatch(r"/api/routes/([a-z0-9-]+)/export.gpx", path)
            if match:
                feature = self.app.feature(match[1])
                if not feature:
                    raise ValueError("Trail not found")
                return self.send(to_gpx(feature["properties"]["name"], feature["geometry"]),
                                 content_type="application/gpx+xml", download="fieldwork-trail.gpx")
            relative = "index.html" if path == "/" else urllib.parse.unquote(path).lstrip("/")
            file = (STATIC / relative).resolve()
            if STATIC.resolve() not in file.parents or not file.is_file():
                return self.send({"error": "Not found"}, 404)
            types = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
                     ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml"}
            return self.send(file.read_bytes(), content_type=types.get(file.suffix, "text/plain; charset=utf-8"))
        except (ValueError, KeyError) as exc:
            return self.send({"error": str(exc)}, 400)
        except Exception:
            self.log_error("Request failed; see application configuration")
            return self.send({"error": "The app could not complete this request. Your saved work is still on disk."}, 500)

    def do_POST(self):
        if not self.trusted_host():
            return self.send({"error": "Localhost only"}, 403)
        origin = self.headers.get("Origin")
        if origin and origin != "http://" + self.headers.get("Host", ""):
            return self.send({"error": "Cross-origin requests are not allowed"}, 403)
        if self.headers.get_content_type() != "application/json":
            return self.send({"error": "Use application/json"}, 415)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 8_000_000:
                raise ValueError("Request must be between 1 byte and 8 MB")
            self.connection.settimeout(20)
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict):
                raise ValueError("Expected a JSON object")
            return self.send(self.app.post(urllib.parse.urlsplit(self.path).path, body))
        except (ValueError, TypeError, KeyError) as exc:
            return self.send({"error": str(exc)}, 400)
        except Exception:
            self.log_error("Action failed")
            return self.send({"error": "The action failed. Your last saved work is unchanged."}, 500)

    def do_DELETE(self):
        if not self.trusted_host() or self.headers.get("Origin", "http://" + self.headers.get("Host", "")) != "http://" + self.headers.get("Host", ""):
            return self.send({"error": "Localhost only"}, 403)
        match = re.fullmatch(r"/api/journal/([a-f0-9]{32})", self.path)
        if not match:
            return self.send({"error": "Not found"}, 404)
        with self.app.store.connect() as db:
            db.execute("DELETE FROM journal WHERE id=?", (match[1],))
        return self.send({"deleted": True})


def main():
    parser = argparse.ArgumentParser(description="Fieldwork: Acadia programming workshop")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8080, type=int)
    parser.add_argument("--data", default=os.environ.get("FIELDWORK_DATA", "./acadia_trail_lab/local-data"))
    parser.add_argument("--jobs", default=os.environ.get("FIELDWORK_JOBS", "./acadia_trail_lab/local-data/jobs"))
    args = parser.parse_args()
    app = Application(args.data, args.jobs)
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.daemon_threads = True
    server.application = app
    def stop_server(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop_server)
    print(f"Fieldwork is ready at http://localhost:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
