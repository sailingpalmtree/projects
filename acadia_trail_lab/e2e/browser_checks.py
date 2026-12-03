"""Full browser checks against a separate Docker project and separate data volume.

Requires Playwright and a Chrome installation. Never edits the learner's volume.
"""

import json
import os
from pathlib import Path
import subprocess
import time
import urllib.request

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / ".workspace/browser"
BASE = "http://127.0.0.1:8766"
ENV = {**os.environ, "FIELDWORK_PORT": "8766"}
COMPOSE = ["docker", "compose", "-p", "fieldwork-acadia-e2e"]
OUT.mkdir(parents=True, exist_ok=True)
CPP = """double total_distance(const std::vector<double>& segments) {
    double total = 0;
    for (double segment : segments) total += segment;
    return total;
}"""
PYTHON = "def total_distance(segments):\n    return sum(segments)\n"
errors = []
checks = []
journal_title = f"Acadia browser validation {time.time_ns()}"


def checked(name):
    checks.append(name)
    print("PASS:", name, flush=True)


def open_path(page, title):
    page.locator('.sidebar nav [data-action="path"]').click()
    page.locator(".path-item").filter(has=page.locator(".path-title", has_text=title)).click()
    expect(page.locator("#missionTitle")).to_contain_text(title)


def run(page, expected):
    page.locator("#runButton").click()
    expect(page.locator("#resultBadge")).to_have_text(expected, timeout=45000)


subprocess.run(COMPOSE + ["up", "-d", "--no-build"], cwd=ROOT, env=ENV, check=True)
try:
    for attempt in range(60):
        try:
            data = json.load(urllib.request.urlopen(BASE + "/api/health"))
            if data["runner_ready"]:
                break
        except OSError:
            pass
        time.sleep(1)
    else:
        raise AssertionError("Docker test app did not become ready")
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("WEB_APP_DRIVER_BROWSER", "/usr/bin/google-chrome"),
                                    headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        page = browser.new_page(viewport={"width": 1440, "height": 1000}, device_scale_factor=1)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(BASE)
        expect(page.locator("#codeEditor")).not_to_have_value("")
        # A previous validation run may have left the test notebook selected.
        open_path(page, "Every trail starts")
        page.locator('[data-language="cpp"]').click()
        page.locator("#trailSelect").select_option(label="Jordan Pond Path")
        page.screenshot(path=str(OUT / "desktop.png"), full_page=True)
        expect(page.locator("#trailSelect")).to_contain_text("Jordan Pond Path")
        assert page.locator(".leaflet-interactive").count() > 100
        checked("Real Acadia map and course load")

        page.locator("#codeEditor").fill("double total_distance(")
        run(page, "Compiler feedback")
        checked("Real compiler feedback reaches the browser")

        page.locator("#codeEditor").fill(CPP)
        run(page, "✓ Feature working")
        assert len(page.locator(".check-results li.passed").all()) == 3
        expect(page.locator("#codeDistance")).to_have_class("computed")
        expect(page.locator("#completionPanel")).to_be_visible()
        page.screenshot(path=str(OUT / "working-feature.png"), full_page=True)
        checked("C++ checks, live selected-trail result, and checkpoint")

        page.locator("#codeEditor").fill("double total_distance(const std::vector<double>& s) { return 0; }")
        run(page, "Something to investigate")
        page.locator("#editorMenuButton").click()
        page.once("dialog", lambda dialog: dialog.accept())
        page.locator("#checkpointButton").click()
        expect(page.locator("#codeEditor")).to_have_value(CPP)
        expect(page.locator("#saveStatus")).to_have_text("Saved locally", timeout=5000)
        page.reload()
        expect(page.locator("#codeEditor")).to_have_value(CPP)
        checked("A failed experiment cannot erase working code; autosave survives reload")

        page.locator('[data-language="python"]').click()
        expect(page.locator("#fileName")).to_have_text("trail_distance.py")
        page.locator("#codeEditor").fill(PYTHON)
        run(page, "✓ Feature working")
        page.locator('.topbar [data-action="tutor"]').click()
        expect(page.locator("#tutorMode")).to_contain_text("Built-in guide")
        page.locator("#drawerHint").click()
        expect(page.locator(".chat-message.assistant").last).to_contain_text("total", timeout=10000)
        page.locator("#solutionButton").click()
        expect(page.locator(".chat-message.assistant").last).to_contain_text("working approach", timeout=10000)
        page.screenshot(path=str(OUT / "contextual-guide.png"), full_page=True)
        page.locator('[data-close="tutorDialog"]').click()
        checked("Independent Python path and honest offline contextual guide")

        open_path(page, "Change the original")
        expect(page.locator("#pythonNote")).to_be_hidden()
        page.locator("#explanation summary").click()
        expect(page.locator("#pythonNote")).to_contain_text("Python has no direct equivalent")
        checked("Advanced concepts are unlocked and language differences are explained")

        page.locator('.sidebar [data-view="journal"]').click()
        page.locator("#newNoteButton").click()
        page.locator("#noteTitle").fill(journal_title)
        page.locator("#noteText").fill("Remember the sketchbook. <img src=x onerror=alert(1)>")
        page.locator("#notePacking").fill("Water\nRain shell")
        page.locator('#noteForm button[type="submit"]').click()
        card = page.locator(".journal-card").filter(has_text=journal_title)
        expect(card).to_be_visible()
        expect(card.locator(".journal-text")).to_contain_text("<img src=x")
        assert card.locator("img").count() == 0
        card.locator('input[type="checkbox"]').first.check()
        expect(card.locator(".packing-list label").first).to_have_class("checked")
        page.reload()
        expect(page.locator(".journal-card").filter(has_text=journal_title)).to_be_visible()
        checked("Journal persistence, usable packing checklist, and safe text rendering")

        page.locator('.sidebar [data-view="explore"]').click()
        gpx = b'''<gpx version="1.1"><trk><name>Private elevation test</name><trkseg>
          <trkpt lat="44.32" lon="-68.25"><ele>10</ele></trkpt>
          <trkpt lat="44.321" lon="-68.251"><ele>50</ele></trkpt>
          <trkpt lat="44.322" lon="-68.252"><ele>30</ele></trkpt>
          <trkpt lat="44.323" lon="-68.253"><ele>60</ele></trkpt>
          </trkseg></trk></gpx>'''
        page.locator("#gpxInput").set_input_files({"name": "my-walk.gpx", "mimeType": "application/gpx+xml", "buffer": gpx})
        expect(page.locator("#importMessage")).to_contain_text("Imported Private elevation test", timeout=10000)
        expect(page.locator("#trailSelect option:checked")).to_have_text("Private elevation test")
        with page.expect_download() as download:
            page.locator("#exportGpx").click()
        assert "<trkseg>" in Path(download.value.path()).read_text()
        checked("Private GPX import, real geometry selection, and GPX export")

        open_path(page, "Count the climbing")
        page.locator("#codeEditor").fill(
            "def elevation_gain(elevations):\n    return sum(max(0,b-a) for a,b in zip(elevations,elevations[1:]))\n")
        run(page, "✓ Feature working")
        expect(page.locator("#liveFeatureText")).to_contain_text("70.0 m")
        expect(page.locator("#liveFeatureSource")).to_have_text("Your imported GPX elevations")
        checked("Authored code processes actual imported elevation data")

        open_path(page, "Put your own trail finder")
        page.locator("#codeEditor").fill(
            "def recommend_trails(trails, max_km):\n    return sorted(t.name for t in trails if t.km <= max_km)\n")
        run(page, "✓ Feature working")
        page.locator("#useRecommendations").click()
        expect(page.locator("#recommendationNotice")).to_be_visible()
        assert page.locator(".trail-item").count() > 10
        page.locator("#trailSearch").fill("Ocean Path")
        expect(page.locator(".trail-item")).to_have_count(1)
        page.reload()
        expect(page.locator("#recommendationNotice")).to_be_visible()
        checked("Capstone-generated trail names drive the real explorer")

        page.locator('.sidebar [data-view="guide"]').click()
        page.locator('#guideView [data-action="sandbox"]').click()
        page.locator("#codeEditor").fill('print("My own experiment")\n')
        run(page, "Experiment complete")
        expect(page.locator("#compilerOutput")).to_contain_text("My own experiment")
        page.locator("#codeEditor").fill("while True:\n    pass\n")
        page.locator("#runButton").click()
        expect(page.locator("#stopButton")).to_be_enabled(timeout=10000)
        page.locator("#stopButton").click()
        expect(page.locator("#resultBadge")).to_have_text("Experiment stopped", timeout=10000)
        checked("Open-ended sandbox and cancellation work end to end")

        page.locator('[data-language="cpp"]').click()
        page.locator('.sidebar [data-view="guide"]').click()
        with page.expect_download() as download:
            page.locator('a[href="/api/export"]').click()
        backup = json.loads(Path(download.value.path()).read_text())
        assert backup["format"] == "fieldwork-backup-v1" and backup["journal"]
        checked("Downloadable local backup includes real saved work")

        mobile = browser.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=1)
        mobile.on("pageerror", lambda error: errors.append(str(error)))
        mobile.goto(BASE)
        expect(mobile.locator("#codeEditor")).not_to_have_value("")
        expect(mobile.locator("#menuButton")).to_be_visible()
        mobile.locator("#menuButton").click()
        expect(mobile.locator("#sidebar")).to_have_class("sidebar open")
        mobile.locator('.sidebar [data-view="learn"]').click()
        expect(mobile.locator("#missionTitle")).to_be_visible()
        mobile.screenshot(path=str(OUT / "mobile.png"), full_page=True)
        assert mobile.evaluate("document.documentElement.scrollWidth <= innerWidth"), "Horizontal overflow"
        checked("Mobile navigation and layout have no horizontal overflow")

        # Block external tiles, not localhost: vector geometry and course remain.
        mobile.route("https://tile.openstreetmap.org/**", lambda route: route.abort())
        mobile.reload()
        expect(mobile.locator("#codeEditor")).not_to_have_value("")
        assert mobile.locator(".leaflet-interactive").count() > 100
        checked("External tile failure does not remove local trail geometry or lessons")
        assert not errors, errors
        browser.close()
finally:
    subprocess.run(COMPOSE + ["stop"], cwd=ROOT, env=ENV, check=False)
    (OUT / "checks.json").write_text(json.dumps({"checks": checks, "page_errors": errors}, indent=2))

print(f"{len(checks)} browser checks passed.")
