import json
import io
import os
from pathlib import Path
import subprocess
import threading
import time
import urllib.error
import urllib.request

import pytest

from acadia_trail_lab.app import Application, Handler, ThreadingHTTPServer, validate_code
from acadia_trail_lab.curriculum import BY_ID, LESSONS, public_lessons
from acadia_trail_lab.geo import bundled_trails, distance_km, parse_gpx, segment_distances, to_gpx
from acadia_trail_lab.runner import build_source, execute
from acadia_trail_lab.store import Store, now
from acadia_trail_lab import tutor


@pytest.fixture
def app(tmp_path):
    jobs = tmp_path / "jobs"
    for directory in ("in", "out", "cancel"):
        (jobs / directory).mkdir(parents=True)
    (jobs / "heartbeat.json").write_text(json.dumps({"time": time.time()}))
    return Application(tmp_path / "data", jobs)


def test_snapshot_contains_named_acadia_trails_with_real_coordinates():
    """The initial trail is real attributed NPS geometry, not an invented route."""
    collection, trails, source = bundled_trails()
    jordan = next(t for t in trails if t["name"] == "Jordan Pond Path")

    assert len(trails) >= 200
    assert 4 < jordan["km"] < 7
    assert 44 < jordan["center"][0] < 45
    assert -69 < jordan["center"][1] < -68
    assert "nps.gov" in source["url"]
    assert len(collection["features"]) == len(trails)


def test_distance_does_not_bridge_disconnected_segments():
    """Separate mapped parts must not acquire an invented connecting distance."""
    geometry = {"type": "MultiLineString", "coordinates": [
        [[-68, 44], [-68.001, 44]], [[-70, 40], [-70.001, 40]],
    ]}

    distances = segment_distances(geometry)

    assert len(distances) == 2
    assert sum(distances) < 1
    assert distance_km([-68, 44], [-68, 44]) == 0


def test_gpx_roundtrip_keeps_separate_track_segments():
    """Export/import preserves segmentation instead of drawing false trail links."""
    geometry = {"type": "MultiLineString", "coordinates": [
        [[-68.2, 44.3], [-68.21, 44.31]], [[-68.4, 44.4], [-68.41, 44.41]],
    ]}

    name, recovered, elevations = parse_gpx(to_gpx("Pond & ridge", geometry).decode())

    assert name == "Pond & ridge"
    assert recovered == geometry
    assert elevations == [[None, None], [None, None]]


@pytest.mark.parametrize("gpx", [
    '<!DOCTYPE gpx [<!ENTITY x "unsafe">]><gpx/>',
    '<gpx><trk><trkseg><trkpt lat="nan" lon="0"/><trkpt lat="1" lon="1"/></trkseg></trk></gpx>',
    '<gpx><rte><rtept lat="91" lon="0"/><rtept lat="1" lon="1"/></rte></gpx>',
    '<gpx><rte><rtept lat="1" lon="0"><ele>nan</ele></rtept><rtept lat="1" lon="1"/></rte></gpx>',
    '<html/>', '<gpx/>', 'not xml',
])
def test_bad_gpx_is_rejected(gpx):
    """Malformed, entity-bearing, or non-finite geographic input never enters storage."""
    with pytest.raises(ValueError):
        parse_gpx(gpx)


def test_draft_changes_never_erase_a_working_checkpoint(tmp_path):
    """Completion snapshots and editable drafts are deliberately separate states."""
    store = Store(tmp_path / "learning.sqlite")
    store.save_draft("trail-distance", "cpp", "working code")
    with store.connect() as db:
        db.execute("INSERT INTO runs VALUES(?,?,?,?,?,NULL)",
                   ("a" * 32, "trail-distance", "cpp", "working code", now()))
    store.finalize("a" * 32, {"status": "passed"})

    store.save_draft("trail-distance", "cpp", "a new broken experiment")
    reopened = Store(tmp_path / "learning.sqlite").all_work()[0]

    assert reopened["checkpoint"] == "working code"
    assert reopened["code"] == "a new broken experiment"
    assert reopened["completed_at"]


def test_late_result_does_not_overwrite_a_newer_draft(tmp_path):
    """A run stores the submitted version even when editing continues during execution."""
    store = Store(tmp_path / "learning.sqlite")
    store.save_draft("miles", "python", "v1")
    with store.connect() as db:
        db.execute("INSERT INTO runs VALUES(?,?,?,?,?,NULL)", ("b" * 32, "miles", "python", "v1", now()))
    store.save_draft("miles", "python", "v2")

    store.finalize("b" * 32, {"status": "passed"})

    assert store.all_work()[0]["code"] == "v2"
    assert store.all_work()[0]["checkpoint"] == "v1"


def test_results_are_finalized_only_once(app):
    """Polling cannot promote an already failed run when its output later changes."""
    trail = app.trails()[1][0]
    job = app.run({"lesson": "miles", "language": "python", "code": "x", "trail_id": trail["id"]})
    path = app.jobs / "out" / f"{job['id']}.json"
    path.write_text(json.dumps({"status": "failed"}))
    assert app.result(job["id"])["status"] == "failed"
    path.write_text(json.dumps({"status": "passed"}))

    assert app.result(job["id"])["status"] == "failed"
    assert app.store.all_work()[0]["completed_at"] is None


def test_missing_runner_does_not_execute_code_on_host(app):
    """There is no silent host-execution fallback when Docker is unavailable."""
    (app.jobs / "heartbeat.json").unlink()
    with pytest.raises(ValueError, match="isolated runner"):
        app.run({"lesson": "miles", "language": "python", "code": "print('hello')"})
    with pytest.raises(RuntimeError, match="outside"):
        execute({"lesson": "miles", "language": "python", "code": ""})


@pytest.mark.parametrize("body", [
    {"lesson": "../../etc/passwd", "language": "cpp", "code": ""},
    {"lesson": "miles", "language": "bash", "code": ""},
    {"lesson": "miles", "language": "cpp", "code": "x" * 30001},
    {"lesson": "miles", "language": "cpp", "code": None},
    {"lesson": "miles", "language": "cpp", "code": "é" * 20000},
])
def test_invalid_jobs_are_rejected_before_queueing(body):
    """Only bounded source code and authored lesson/language identifiers are accepted."""
    with pytest.raises(ValueError):
        validate_code(body)


def test_public_curriculum_keeps_solutions_behind_explicit_action():
    """Initial page data has no worked answers or executable grader expressions."""
    lessons = public_lessons()

    assert all("solution" not in item for item in lessons)
    assert all("cpp" not in check and "python" not in check for item in lessons for check in item["cases"])
    assert BY_ID["miles"]["solution"]["cpp"]


@pytest.mark.parametrize("language", ["cpp", "python"])
def test_every_lesson_has_authored_guidance_and_checks(language):
    """Both language tracks have real tasks, boundary checks, hints, and transfer work."""
    for item in LESSONS:
        assert item["starter"][language] != item["solution"][language]
        assert len(item["cases"]) >= 2
        assert len(item["hints"]) == 3
        assert item["explanation"] and item["transfer"]
        assert build_source({"lesson": item["id"], "language": language, "code": item["starter"][language]})


def test_guide_never_sends_data_without_explicit_cloud_consent(monkeypatch):
    """Configuring a key alone cannot make the offline guide contact a provider."""
    monkeypatch.setenv("OPENAI_API_KEY", "test-do-not-send")
    monkeypatch.setattr(tutor.urllib.request, "urlopen", lambda *a, **k: pytest.fail("Unexpected network request"))

    response = tutor.reply("references", "cpp", "private draft", "Explain references", cloud_consent=False)

    assert response["mode"] == "guide"
    assert "offline guide" in response["text"]


def test_worked_solution_requires_no_cloud_provider(monkeypatch):
    """A learner can request an answer without buying AI access or being trapped by hints."""
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    response = tutor.reply("miles", "cpp", "", "Show me the answer", kind="solution")

    assert response["mode"] == "guide"
    assert "1.609344" in response["text"]
    assert "inverse conversion" in response["text"]


def test_asking_not_to_show_a_solution_does_not_reveal_one(monkeypatch):
    """Help remains small by default even when the question contains 'solution'."""
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    response = tutor.reply("miles", "cpp", "", "Don't show me the solution; just explain the units.")

    assert "```" not in response["text"]
    assert "offline guide" in response["text"]


def test_chat_keeps_ai_provenance_after_reopening(tmp_path):
    """Historic cloud messages must not be relabeled as authored offline guidance."""
    store = Store(tmp_path / "learning.sqlite")
    store.add_chat("miles", "cpp", "assistant", "Example answer", "ai")

    assert Store(tmp_path / "learning.sqlite").chat("miles", "cpp")[0]["mode"] == "ai"


def test_journal_and_gpx_survive_restart_without_external_services(app):
    """Useful real-world features persist independently of AI and mapping availability."""
    entry = app.post("/api/journal", {"title": "Next Acadia trip", "date": "2027-07-01", "notes": "Bring a sketchbook", "packing": "Water\nShell"})
    route = app.post("/api/import", {"gpx": '<gpx><trk><name>My walk</name><trkseg><trkpt lat="44.3" lon="-68.2"/><trkpt lat="44.31" lon="-68.21"/></trkseg></trk></gpx>'})

    reopened = Application(app.store.path.parent, app.jobs)

    assert reopened.store.journal()[0]["id"] == entry["id"]
    assert reopened.feature(route["trail"]["id"])["properties"]["name"] == "My walk"


def test_backup_merge_does_not_overwrite_current_work(app):
    """Restoring a backup is additive and cannot replace an existing experiment."""
    app.store.save_draft("miles", "cpp", "current")
    backup = app.store.export()
    backup["work"][0]["code"] = "older"

    app.restore_backup(backup)

    assert app.store.all_work()[0]["code"] == "current"


def test_backup_restores_checkpoint_and_reflection_as_restored(app, tmp_path):
    """A move to another computer retains useful history without claiming a fresh run."""
    app.store.save_draft("miles", "cpp", "draft")
    with app.store.connect() as db:
        db.execute("INSERT INTO runs VALUES(?,?,?,?,?,NULL)",
                   ("c" * 32, "miles", "cpp", "working", now()))
    app.store.finalize("c" * 32, {"status": "passed"})
    app.post("/api/reflection", {"lesson": "miles", "language": "cpp", "reflection": "independent"})
    target = Application(tmp_path / "other-device", app.jobs)

    target.restore_backup(app.store.export())
    restored = target.store.all_work()[0]

    assert restored["code"] == "draft"
    assert restored["checkpoint"] == "working"
    assert restored["completed_at"]
    assert restored["reflection"] == "independent"
    assert restored["restored"] == 1


def test_backup_preserves_imported_elevations(app, tmp_path):
    """Restoring an outdoor journal must not silently drop its route elevation data."""
    app.post("/api/import", {"gpx": '<gpx><rte><name>My route</name><rtept lat="44" lon="-68"><ele>10</ele></rtept><rtept lat="44.01" lon="-68.01"><ele>40</ele></rtept></rte></gpx>'})
    target = Application(tmp_path / "other-device", app.jobs)

    target.restore_backup(app.store.export())

    assert target.store.routes()[0]["properties"]["elevations"] == [[10, 40]]


def test_backup_can_recover_checkpoint_without_replacing_an_existing_draft(app):
    """A starter or newer draft must not block recovery of the learner's working history."""
    app.store.save_draft("miles", "cpp", "my current experiment")
    backup = {
        "format": "fieldwork-backup-v1",
        "work": [{"lesson": "miles", "language": "cpp", "code": "old draft",
                  "checkpoint": "checked code", "completed_at": now(), "reflection": "independent"}],
    }

    app.restore_backup(backup)
    restored = app.store.all_work()[0]

    assert restored["code"] == "my current experiment"
    assert restored["checkpoint"] == "checked code"
    assert restored["restored"] == 1


def test_cloud_tutor_sends_only_explicit_context_and_labels_response(monkeypatch):
    """The consented provider adapter is tested without charging or leaking a real key."""
    monkeypatch.setenv("OPENAI_API_KEY", "fake-test-key")
    requests = []
    def fake_provider(request, timeout):
        requests.append(request)
        return io.BytesIO(json.dumps({"output": [{"type": "message", "content": [
            {"type": "output_text", "text": "Try tracing the counter."}]}]}).encode())
    monkeypatch.setattr(tutor.urllib.request, "urlopen", fake_provider)

    result = tutor.reply("miles", "cpp", "current draft", "Explain this", cloud_consent=True,
                         last_result={"status": "failed", "matches_current_draft": False})
    payload = json.loads(requests[0].data)
    context = json.loads(payload["input"][0]["content"])

    assert result == {"mode": "ai", "text": "Try tracing the counter."}
    assert payload["store"] is False
    assert context["code"] == "current draft"
    assert context["last_checks"]["matches_current_draft"] is False
    assert "journal" not in context and "coordinates" not in context
    assert "fake-test-key" not in result["text"]


def test_live_learner_inputs_preserve_separate_elevation_segments(app):
    """Ascent inputs never introduce an artificial climb between separate GPX segments."""
    route = app.post("/api/import", {"gpx": '<gpx><trk><trkseg><trkpt lat="44" lon="-68"><ele>10</ele></trkpt><trkpt lat="44.01" lon="-68.01"><ele>20</ele></trkpt></trkseg><trkseg><trkpt lat="44.02" lon="-68.02"><ele>200</ele></trkpt><trkpt lat="44.03" lon="-68.03"><ele>210</ele></trkpt></trkseg></trk></gpx>'})

    job = app.run({"lesson": "elevation", "language": "python",
                   "code": "def elevation_gain(e): return 0", "trail_id": route["trail"]["id"]})
    queued = json.loads((app.jobs / "in" / f"{job['id']}.json").read_text())

    assert queued["live"]["elevation_parts"] == [[10, 20], [200, 210]]
    assert "imported GPX" in queued["live"]["elevation_source"]


def test_published_trail_finder_survives_restart(app):
    """A checked feature can stay useful between learning sessions."""
    job = app.run({"lesson": "my-trail-finder", "language": "python", "code": "checked version"})
    result = {"status": "passed", "feature_preview": {"value": ["Ocean Path"]}}
    (app.jobs / "out" / f"{job['id']}.json").write_text(json.dumps(result))

    app.post("/api/recommendations", {"run": job["id"]})
    restarted = Application(app.store.path.parent, app.jobs)

    assert restarted.bootstrap()["recommendations"]["names"] == ["Ocean Path"]


def test_failed_code_cannot_replace_published_trail_finder(app):
    """An unsuccessful experiment cannot become the explorer's working feature."""
    job = app.run({"lesson": "my-trail-finder", "language": "cpp", "code": "broken"})
    (app.jobs / "out" / f"{job['id']}.json").write_text(json.dumps({"status": "failed"}))

    with pytest.raises(ValueError, match="passing"):
        app.post("/api/recommendations", {"run": job["id"]})

    assert app.store.setting("recommendations") is None


def test_weather_failure_is_honest_and_uses_labeled_stale_cache(app, monkeypatch):
    """No simulated forecast is substituted when the provider is unreachable."""
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(OSError("offline")))
    trail = app.trails()[1][0]

    unavailable = app.weather(trail["id"])
    lat, lon = trail["center"]
    app.store.set_setting(f"weather:{round(lat,3)}:{round(lon,3)}",
                          {"cached_at": 0, "retrieved_at": "2026-01-01", "data": {"hourly": {}}})
    stale = app.weather(trail["id"])

    assert unavailable["unavailable"] is True
    assert stale["stale"] is True


@pytest.fixture
def server(app):
    instance = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    instance.application = app
    thread = threading.Thread(target=instance.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{instance.server_port}"
    instance.shutdown()
    instance.server_close()
    thread.join()


@pytest.mark.parametrize("headers", [
    {"Host": "attacker.example"},
    {"Origin": "https://attacker.example"},
])
def test_http_blocks_rebinding_and_cross_origin_writes(server, headers):
    """A remote website cannot use a browser to mutate the localhost learning app."""
    request = urllib.request.Request(server + "/api/preferences", data=b'{}',
                                     headers={"Content-Type": "application/json", **headers})

    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(request)

    assert error.value.code == 403


def test_http_serves_app_with_security_headers(server):
    """The actual HTTP boundary serves the app and prevents embedding or sniffing."""
    with urllib.request.urlopen(server + "/") as response:
        assert response.status == 200
        assert response.headers["X-Frame-Options"] == "DENY"
        assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
        assert b"fieldwork" in response.read()


def test_mac_launcher_uses_the_port_actually_published_by_compose(tmp_path):
    """The double-click launcher respects Compose/.env ports without sourcing shell input."""
    binaries = tmp_path / "bin"
    binaries.mkdir()
    log = tmp_path / "opened-url"
    scripts = {
        "docker": '#!/bin/sh\nif [ "$1 $2" = "compose port" ]; then echo 127.0.0.1:9876; fi\nexit 0\n',
        "curl": "#!/bin/sh\nexit 0\n",
        "open": '#!/bin/sh\nprintf "%s" "$1" > "$FIELDWORK_TEST_LAUNCH_LOG"\n',
    }
    for name, script in scripts.items():
        file = binaries / name
        file.write_text(script)
        file.chmod(0o755)
    launcher = Path(__file__).resolve().parents[1] / "Start Fieldwork.command"

    subprocess.run(["bash", str(launcher)], check=True, timeout=5, capture_output=True,
                   env={**os.environ, "PATH": f"{binaries}:{os.environ['PATH']}",
                        "FIELDWORK_TEST_LAUNCH_LOG": str(log)})

    assert log.read_text() == "http://localhost:9876"
