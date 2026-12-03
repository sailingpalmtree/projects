"""Explicit browser checks against a running app; uses disposable saved canvases."""

import json
import os
import shutil
from pathlib import Path
from uuid import uuid4

import pytest
from playwright.sync_api import expect, sync_playwright

URL = os.environ.get("MINDMAP_TEST_URL", "http://127.0.0.1:5080")
HEADERS = {"X-Requested-With": "mindmap-canvas"}


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as playwright:
        chrome = os.environ.get("WEB_APP_DRIVER_BROWSER") or shutil.which("google-chrome") or shutil.which("chromium")
        browser = playwright.chromium.launch(
            **({"executable_path": chrome} if chrome else {}),
            args=["--no-sandbox", "--disable-dev-shm-usage"],
        )
        yield browser
        browser.close()


@pytest.fixture
def editor(browser):
    context = browser.new_context(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
    sample = context.request.get(f"{URL}/api/example").json()
    marker = f"E2E-{uuid4()}"
    sample["name"] = marker
    response = context.request.post(f"{URL}/api/canvases", data={"document": sample}, headers=HEADERS)
    assert response.status == 201
    record = response.json()
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("dialog", lambda dialog: dialog.accept())
    page.goto(URL)
    expect(page.get_by_label("Canvas name")).to_have_value(marker)
    expect(page.get_by_test_id("box-platform")).to_be_visible()
    yield page, context, record
    # Only remove this test's uniquely named records, not user canvases.
    for item in context.request.get(f"{URL}/api/canvases").json()["canvases"]:
        if item["name"].startswith(marker):
            context.request.delete(f"{URL}/api/canvases/{item['id']}", data={"revision": item["revision"]}, headers=HEADERS)
    context.close()
    assert errors == [], errors


def export_document(page):
    with page.expect_download() as download:
        page.get_by_role("button", name="Export JSON", exact=True).click()
    return json.loads(Path(download.value.path()).read_text())


def settle_canvas(page):
    """Wait for pan/zoom animation to stop before comparing persisted viewports."""
    page.evaluate("""() => new Promise(resolve => {
      const viewport = document.querySelector('.react-flow__viewport');
      let previous = '', stableFrames = 0;
      function sample() {
        const current = viewport.style.transform;
        stableFrames = current === previous ? stableFrames + 1 : 0;
        previous = current;
        if (stableFrames >= 4) resolve();
        else requestAnimationFrame(sample);
      }
      requestAnimationFrame(sample);
    })""")


def save(page, *, wait_for_viewport=True):
    if wait_for_viewport:
        settle_canvas(page)
    with page.expect_response(lambda response: "/api/canvases/" in response.url and response.request.method == "PUT") as response:
        page.get_by_role("button", name="Save", exact=True).click()
    assert response.value.status == 200, response.value.text()
    expect(page.locator(".save-status")).to_contain_text("Saved ·")
    return response.value.json()


@pytest.fixture
def timed_editor(editor):
    """Pause browser time after loading so confirmation expiry is deterministic."""
    page, _context, record = editor
    page.clock.install(time=0)
    page.reload()
    expect(page.get_by_label("Canvas name", exact=True)).to_have_value(record["name"])
    page.clock.pause_at(60)
    return editor


def test_ubuntu_shortcut_hints_and_control_shortcuts(editor):
    """Hints use Ubuntu keys, and the displayed save/undo/redo shortcuts work."""
    page, _context, record = editor
    expect(page.locator(".shortcut kbd")).to_have_text(["Ctrl+S", "Ctrl+Z", "Ctrl+Shift+Z", "Ctrl+C", "Ctrl+V"])
    expect(page.get_by_role("button", name="Save", exact=True)).to_have_attribute("title", "Save to SQLite (Ctrl+S)")
    page.get_by_label("Canvas name", exact=True).fill(record["name"] + "-keyboard")
    with page.expect_response(lambda response: response.request.method == "PUT" and "/api/canvases/" in response.url) as response:
        page.get_by_label("Canvas name", exact=True).press("Control+s")
    assert response.value.status == 200
    assert response.value.json()["name"] == record["name"] + "-keyboard"
    page.get_by_role("button", name="+ Box", exact=True).click()
    expect(page.get_by_test_id("box-new-box")).to_be_visible()
    page.keyboard.press("Control+z")
    expect(page.get_by_test_id("box-new-box")).to_have_count(0)
    page.keyboard.press("Control+Shift+z")
    expect(page.get_by_test_id("box-new-box")).to_be_visible()


def test_reload_saved_tooltip_matches_latest_saved_version_and_discards_local_edits(editor):
    """Reload targets the current record's latest save, replacing edits and history."""
    page, context, record = editor
    page.get_by_label("Canvas name", exact=True).fill(record["name"] + "-local-edits")
    page.get_by_role("button", name="+ Box", exact=True).click()
    latest = {**record["document"], "name": record["name"] + "-newer-save"}
    updated = context.request.put(f"{URL}/api/canvases/{record['id']}",
                                  data={"revision": record["revision"], "document": latest}, headers=HEADERS)
    assert updated.status == 200
    button = page.get_by_role("button", name="Reload saved", exact=True)
    description = button.get_attribute("title")
    assert f"latest saved version of “{record['name']}”" in description
    assert "including newer saves from other tabs" in description
    assert "clears undo/redo history" in description
    assert "discarding unsaved edits requires confirmation" in description
    assert "Save copy or export JSON first" in description
    assert "Other saved canvases are unaffected" in description
    expect(button).to_have_accessible_description(description)
    with page.expect_event("dialog") as confirmation:
        button.click()
    assert "Discard unsaved changes?" in confirmation.value.message
    expect(page.get_by_label("Canvas name", exact=True)).to_have_value(latest["name"])
    expect(page.get_by_test_id("box-new-box")).to_have_count(0)
    expect(page.get_by_role("button", name="Undo", exact=True)).to_be_disabled()
    expect(page.get_by_role("button", name="Redo", exact=True)).to_be_disabled()
    stored = context.request.get(f"{URL}/api/canvases/{record['id']}").json()
    assert stored["revision"] == updated.json()["revision"]
    assert stored["document"] == latest


def test_delete_saved_tooltip_matches_single_record_scope_and_preserves_open_edits(editor):
    """Deleting a saved record keeps local edits and leaves separately saved copies alone."""
    page, context, record = editor
    copy_document = {**record["document"], "name": record["name"] + "-copy"}
    copy = context.request.post(f"{URL}/api/canvases", data={"document": copy_document}, headers=HEADERS)
    assert copy.status == 201
    copy = copy.json()
    page.get_by_label("Canvas name", exact=True).fill(record["name"] + "-local-edits")
    page.get_by_role("button", name="+ Box", exact=True).click()
    before = export_document(page)
    button = page.get_by_role("button", name="Delete saved", exact=True)
    description = button.get_attribute("title")
    assert f"Delete only the saved canvas “{record['name']}”" in description
    assert "not other canvases or separate saved copies" in description
    assert "all current edits remain as an unsaved copy" in description
    assert "Requires confirmation; deletion cannot be undone" in description
    assert "no older saved revisions are kept" in description
    assert "deletion is blocked until you reload" in description
    expect(button).to_have_accessible_description(description)
    with page.expect_event("dialog") as confirmation:
        button.click()
    assert record["name"] in confirmation.value.message
    assert "cannot be undone" in confirmation.value.message
    expect(page.locator(".message")).to_contain_text("Saved record deleted")
    expect(page.locator(".save-status")).to_have_text("Unsaved changes")
    assert export_document(page) == before
    assert context.request.get(f"{URL}/api/canvases/{record['id']}").status == 404
    assert context.request.get(f"{URL}/api/canvases/{copy['id']}").json() == copy


def test_delete_saved_blocks_stale_revision_without_deleting_or_losing_edits(editor):
    """A newer save elsewhere blocks deletion, as promised by the tooltip."""
    page, context, record = editor
    page.get_by_label("Canvas name", exact=True).fill(record["name"] + "-local-edits")
    latest = {**record["document"], "name": record["name"] + "-newer-save"}
    updated = context.request.put(f"{URL}/api/canvases/{record['id']}",
                                  data={"revision": record["revision"], "document": latest}, headers=HEADERS)
    assert updated.status == 200
    page.get_by_role("button", name="Delete saved", exact=True).click()
    expect(page.get_by_role("alert")).to_contain_text("changed in another tab")
    expect(page.get_by_label("Canvas name", exact=True)).to_have_value(record["name"] + "-local-edits")
    assert context.request.get(f"{URL}/api/canvases/{record['id']}").json() == updated.json()


@pytest.mark.parametrize("reduced_motion", ["no-preference", "reduce"])
def test_save_confirmation_uses_full_button_fill_then_reverts_after_three_seconds(timed_editor, reduced_motion):
    """Success text fits over a full-height shrinking fill, without a timer or live-region spam."""
    page, _context, _record = timed_editor
    page.emulate_media(reduced_motion=reduced_motion)
    button = page.get_by_role("button", name="Save", exact=True)
    label = button.locator(".save-button-label")
    idle_font_size = label.evaluate("el => parseFloat(getComputedStyle(el).fontSize)")
    save(page, wait_for_viewport=False)
    fill = button.locator(".save-progress-fill")
    expect(button).to_have_text("Saved successfully")
    expect(button).to_be_enabled()
    expect(page.locator(".save-announcement")).to_have_text("Saved to SQLite")
    expect(page.locator(".message")).to_have_count(0)
    expect(fill).to_be_visible()
    assert label.evaluate("el => parseFloat(getComputedStyle(el).fontSize)") < idle_font_size
    button_bounds = button.bounding_box()
    label_bounds = label.bounding_box()
    track_bounds = button.locator(".save-progress-track").bounding_box()
    assert label_bounds["x"] >= button_bounds["x"] + 1
    assert label_bounds["x"] + label_bounds["width"] <= button_bounds["x"] + button_bounds["width"] - 1
    assert track_bounds["height"] > button_bounds["height"] * 0.9
    assert track_bounds["width"] > button_bounds["width"] * 0.9
    if reduced_motion == "reduce":
        expect(fill).to_have_css("animation-name", "none")
    else:
        expect(fill).to_have_css("animation-duration", "3s")
        expect(fill).to_have_css("animation-name", "save-progress")
        # CSS animations use the document timeline, independently of the mocked JS clock.
        fill.evaluate("el => { const animation = el.getAnimations()[0]; animation.pause(); animation.currentTime = 1500; }")
        expect(fill).to_have_css("transform", "matrix(0.5, 0, 0, 1, 0, 0)")
        assert abs(fill.bounding_box()["width"] - track_bounds["width"] / 2) < 1
        assert fill.bounding_box()["height"] == track_bounds["height"]
    page.clock.fast_forward(2000)
    expect(button).to_have_text("Saved successfully")
    expect(page.locator(".save-announcement")).to_have_text("Saved to SQLite")
    page.clock.fast_forward(999)
    expect(fill).to_be_visible()
    page.clock.fast_forward(1)
    expect(fill).to_have_count(0)
    expect(button).to_have_text("Save")
    expect(page.locator(".save-announcement")).to_be_empty()
    expect(page.locator(".save-status")).to_contain_text("Saved ·")


@pytest.mark.parametrize("width", [1440, 850, 600])
def test_save_feedback_never_shifts_the_header_or_canvas(timed_editor, width):
    """Idle, saving, saved, and expired states keep identical geometry at every responsive breakpoint."""
    page, _context, _record = timed_editor
    page.set_viewport_size({"width": width, "height": 1000})
    page.clock.run_for(300)  # Flush responsive layout and any initial viewport animation.
    button = page.get_by_role("button", name="Save", exact=True)

    def geometry():
        return (
            button.bounding_box(),
            page.locator(".topbar").bounding_box(),
            page.locator(".canvas-area").bounding_box(),
            page.locator(".react-flow__viewport").get_attribute("style"),
        )

    before = geometry()
    pending = []

    def delay(route):
        if route.request.method == "PUT":
            pending.append(route)
        else:
            route.continue_()

    page.route("**/api/canvases/*", delay)
    button.click()
    expect(button).to_be_disabled()
    expect(button).to_have_text("Saving…")
    assert geometry() == before
    assert len(pending) == 1
    pending[0].continue_()
    expect(button).to_have_text("Saved successfully")
    expect(button.locator(".save-progress-fill")).to_be_visible()
    expect(page.locator(".message")).to_have_count(0)
    assert geometry() == before
    page.clock.fast_forward(3000)
    expect(button).to_have_text("Save")
    assert geometry() == before


@pytest.mark.parametrize("save_action", ["Save", "Save copy"])
def test_saving_again_restarts_the_full_button_progress(timed_editor, save_action):
    """Every successful save, including a copy, creates a new fill and a fresh three-second confirmation."""
    page, _context, _record = timed_editor
    save(page, wait_for_viewport=False)
    original_fill = page.locator(".save-progress-fill").element_handle()
    assert original_fill is not None
    page.clock.fast_forward(1000)
    expect(page.get_by_role("button", name="Save", exact=True)).to_have_text("Saved successfully")
    page.get_by_role("button", name=save_action, exact=True).click()
    expect(page.locator(".save-progress-fill")).to_be_visible()
    assert original_fill.evaluate("el => !el.isConnected")
    page.clock.fast_forward(2000)  # The previous confirmation's original expiry.
    expect(page.get_by_role("button", name="Save", exact=True)).to_have_text("Saved successfully")
    page.clock.fast_forward(999)
    expect(page.locator(".save-progress-fill")).to_be_visible()
    page.clock.fast_forward(1)
    expect(page.locator(".save-progress-fill")).to_have_count(0)
    expect(page.get_by_role("button", name="Save", exact=True)).to_have_text("Save")


def test_editing_clears_save_feedback_without_timing_out_later_messages(timed_editor):
    """New edits clear the saved state and cancel its timer without clearing later informational messages."""
    page, _context, record = timed_editor
    save(page, wait_for_viewport=False)
    page.clock.fast_forward(2000)
    page.get_by_label("Canvas name", exact=True).fill(record["name"] + "-edited")
    expect(page.get_by_role("button", name="Save", exact=True)).to_have_text("Save")
    expect(page.locator(".save-status")).to_have_text("Unsaved changes")
    expect(page.locator(".save-progress-fill")).to_have_count(0)
    expect(page.locator(".message")).to_have_count(0)
    page.get_by_role("button", name="Delete saved", exact=True).click()
    expect(page.locator(".message")).to_contain_text("Saved record deleted")
    page.clock.fast_forward(20000)
    expect(page.locator(".message")).to_contain_text("Saved record deleted")
    page.get_by_role("button", name="Dismiss message", exact=True).click()
    expect(page.locator(".message")).to_have_count(0)


def test_save_errors_do_not_auto_dismiss(timed_editor):
    """An error replacing a save confirmation remains visible after the old countdown expires."""
    page, context, record = timed_editor
    saved = save(page, wait_for_viewport=False)
    page.clock.fast_forward(2000)
    response = context.request.put(f"{URL}/api/canvases/{record['id']}",
                                   data={"revision": saved["revision"], "document": saved["document"]}, headers=HEADERS)
    assert response.status == 200
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.get_by_role("alert")).to_contain_text("changed in another tab")
    expect(page.locator(".save-progress-fill")).to_have_count(0)
    expect(page.get_by_role("button", name="Save", exact=True)).to_have_text("Save")
    page.clock.fast_forward(20000)
    expect(page.get_by_role("alert")).to_contain_text("changed in another tab")


def test_new_box_and_description_ids_are_short_unique_and_survive_roundtrips(editor):
    """New elements get readable IDs, title typing keeps focus, and Save/Import preserve IDs."""
    page, _context, record = editor
    page.get_by_role("button", name="+ Box", exact=True).click()
    expect(page.locator(".element-id")).to_have_text("ID: new-box")
    title = page.get_by_label("Element title", exact=True)
    title.fill("")
    title.press_sequentially("API Gateway")
    expect(title).to_have_value("API Gateway")
    expect(page.locator(".element-id")).to_have_text("ID: api-gateway")
    page.get_by_role("button", name="+ Box", exact=True).click()
    title.fill("API Gateway")
    expect(page.locator(".element-id")).to_have_text("ID: api-gateway-01")
    page.get_by_role("button", name="+ Box", exact=True).click()
    page.get_by_role("button", name="+ Box", exact=True).click()
    expect(page.locator(".element-id")).to_have_text("ID: new-box-01")
    page.get_by_role("button", name="+ Add description inside", exact=True).click()
    expect(page.locator(".element-id")).to_have_text("ID: description")
    page.get_by_role("button", name="+ Add description inside", exact=True).click()
    expect(page.locator(".element-id")).to_have_text("ID: description-01")
    saved = save(page)["document"]
    ids = {node["id"] for node in saved["nodes"]}
    assert len(ids) == len(saved["nodes"])
    assert {"api-gateway", "api-gateway-01", "new-box", "new-box-01", "description", "description-01"} <= ids
    assert {node["id"] for node in record["document"]["nodes"]} <= ids
    page.reload()
    assert export_document(page)["nodes"] == saved["nodes"]
    page.get_by_label("Import JSON file", exact=True).set_input_files({
        "name": "readable-ids.json", "mimeType": "application/json", "buffer": json.dumps(saved).encode(),
    })
    expect(page.locator(".save-status")).to_contain_text("Unsaved")
    assert export_document(page)["nodes"] == saved["nodes"]


def test_renaming_boxes_rewires_nesting_and_arcs_with_undo_and_redo(editor):
    """Parent and endpoint ID changes preserve graph links and history restores selection as well as IDs."""
    page, _context, _record = editor
    page.locator(".outline button").filter(has_text="Platform").click()
    before = export_document(page)
    page.get_by_label("Element title", exact=True).fill("Delivery pipeline")
    renamed = export_document(page)
    assert next(node for node in renamed["nodes"] if node["id"] == "gateway")["parent_id"] == "delivery-pipeline"
    assert next(node for node in renamed["nodes"] if node["id"] == "worker")["parent_id"] == "delivery-pipeline"
    page.get_by_role("button", name="Undo", exact=True).click()
    expect(page.get_by_label("Element title", exact=True)).to_have_value("Platform")
    assert export_document(page)["nodes"] == before["nodes"]
    page.get_by_role("button", name="Redo", exact=True).click()
    expect(page.get_by_label("Element title", exact=True)).to_have_value("Delivery pipeline")
    expect(page.locator(".element-id")).to_have_text("ID: delivery-pipeline")
    page.locator(".outline button").filter(has_text="API gateway").click()
    page.get_by_label("Element title", exact=True).fill("Edge API")
    renamed = save(page)["document"]
    assert next(node for node in renamed["nodes"] if node["id"] == "edge-api")["parent_id"] == "delivery-pipeline"
    assert next(edge for edge in renamed["edges"] if edge["id"] == "request")["target"] == "edge-api"
    assert next(edge for edge in renamed["edges"] if edge["id"] == "jobs")["source"] == "edge-api"
    expect(page.locator(".react-flow__edge")).to_have_count(3)
    page.reload()
    assert export_document(page)["nodes"] == renamed["nodes"]
    assert export_document(page)["edges"] == renamed["edges"]


def test_new_arcs_get_title_ids_with_duplicate_suffixes_and_undo(editor):
    """Arc creation and title edits use short unique IDs without changing endpoint references."""
    page, _context, _record = editor
    for source, target in [("workspace", "platform"), ("storage", "worker")]:
        page.get_by_role("button", name="Connect boxes", exact=True).click()
        page.get_by_test_id(f"box-{source}").locator(".box-heading").click()
        page.get_by_test_id(f"box-{target}").locator(".box-heading").click()
    created = export_document(page)
    new_arcs = [edge for edge in created["edges"] if edge["title"] == "relates to"]
    assert [edge["id"] for edge in new_arcs] == ["relates-to", "relates-to-01"]
    page.get_by_label("Element title", exact=True).fill("depends on")
    expect(page.locator(".element-id")).to_have_text("ID: depends-on")
    page.get_by_test_id("arc-relates-to").get_by_role("button", name="Edit connection relates to", exact=True).click()
    page.get_by_label("Element title", exact=True).fill("depends on")
    expect(page.locator(".element-id")).to_have_text("ID: depends-on-01")
    page.get_by_role("button", name="Undo", exact=True).click()
    expect(page.get_by_label("Element title", exact=True)).to_have_value("relates to")
    expect(page.locator(".element-id")).to_have_text("ID: relates-to")
    page.get_by_role("button", name="Redo", exact=True).click()
    expect(page.locator(".element-id")).to_have_text("ID: depends-on-01")
    saved = save(page)["document"]
    renamed = [edge for edge in saved["edges"] if edge["title"] == "depends on"]
    assert [edge["id"] for edge in renamed] == ["depends-on-01", "depends-on"]
    assert [(edge["source"], edge["target"]) for edge in renamed] == [(edge["source"], edge["target"]) for edge in new_arcs]
    page.reload()
    assert export_document(page)["edges"] == saved["edges"]
    expect(page.locator(".react-flow__edge")).to_have_count(5)


def test_box_properties_descriptions_attributes_and_colors_persist(editor):
    """All editable box metadata, including nested long notes, survives reload."""
    page, context, record = editor
    page.locator(".outline button").filter(has_text="API gateway").click()
    page.get_by_label("Element title", exact=True).fill("Gateway revised")
    page.get_by_label("New label", exact=True).fill("reviewed")
    page.get_by_role("button", name="Add label", exact=True).click()
    page.get_by_label("Attribute priority", exact=True).select_option("low")
    page.get_by_label("New attribute key", exact=True).fill("owner-team")
    page.get_by_label("New attribute value", exact=True).fill("Infrastructure")
    page.get_by_role("button", name="Add attribute", exact=True).click()
    page.get_by_role("radio", name="Blush", exact=True).click()
    expect(page.get_by_test_id("box-gateway-revised")).to_have_css("background-color", "rgb(243, 229, 231)")

    page.get_by_role("button", name="+ Add description inside", exact=True).click()
    notes = "A longer explanation.\n" + "This note can contain much more detail than a label. " * 30
    page.get_by_label("Box description", exact=True).fill(notes)
    expect(page.get_by_label("Parent box", exact=True)).to_have_value("gateway-revised")
    result = save(page)
    gateway = next(node for node in result["document"]["nodes"] if node["id"] == "gateway-revised")
    description = next(node for node in result["document"]["nodes"] if node["title"] == "Description")
    assert gateway["color"] == "rose"
    assert gateway["attributes"]["priority"] == "low"
    assert gateway["attributes"]["owner-team"] == "Infrastructure"
    assert "reviewed" in gateway["labels"]
    assert description["parent_id"] == "gateway-revised"
    assert description["description"] == notes.strip()
    page.reload()
    expect(page.get_by_test_id("box-gateway-revised")).to_have_css("background-color", "rgb(243, 229, 231)")
    page.locator(".outline button").filter(has_text="Description").click()
    expect(page.get_by_label("Box description", exact=True)).to_have_value(notes.strip())
    stored = context.request.get(f"{URL}/api/canvases/{record['id']}").json()
    assert stored["document"] == result["document"]


@pytest.mark.parametrize("node_id,title", [("workspace", "Customer workspace"), ("worker", "Background worker")])
def test_description_collapse_is_independent_and_round_trips(editor, node_id, title):
    """Root and nested descriptions hide without changing their text, labels, or geometry."""
    page, _context, _record = editor
    page.locator(".outline button").filter(has_text=title).click()
    notes = "Detailed notes.\n" + "Keep this longer explanation inside the box. " * 12
    page.get_by_label("Box description", exact=True).fill(notes)
    page.get_by_role("button", name="Fit view", exact=True).click()
    settle_canvas(page)
    box = page.get_by_test_id(f"box-{node_id}")
    toggle = box.get_by_role("button", name=f"Toggle description of {title}", exact=True)
    expect(toggle).to_have_attribute("aria-expanded", "true")
    expect(box.locator(".box-description")).to_have_text(notes.strip())
    before = next(node for node in export_document(page)["nodes"] if node["id"] == node_id)
    toggle.click()
    expect(toggle).to_have_attribute("aria-expanded", "false")
    expect(box.locator(".box-description")).to_have_count(0)
    expect(box.locator(".box-labels")).to_be_visible()
    expect(page.get_by_label("Collapse description", exact=True)).to_be_checked()
    after = next(node for node in export_document(page)["nodes"] if node["id"] == node_id)
    assert after == {**before, "description_collapsed": True}
    box.get_by_role("button", name=f"Toggle labels of {title}", exact=True).click()
    box.get_by_role("button", name=f"Collapse box {title}", exact=True).click()
    box.get_by_role("button", name=f"Expand box {title}", exact=True).click()
    expect(toggle).to_have_attribute("aria-expanded", "false")
    expect(box.locator(".box-labels")).to_have_count(0)
    saved = save(page)["document"]
    page.reload()
    assert export_document(page) == saved
    expect(toggle).to_have_attribute("aria-expanded", "false")
    page.locator(".outline button").filter(has_text=title).click()
    page.get_by_label("Collapse description", exact=True).uncheck()
    expect(box.locator(".box-description")).to_have_text(notes.strip())
    expect(box.locator(".box-labels")).to_have_count(0)
    settle_canvas(page)
    exported = export_document(page)
    exported["name"] += "-description-import"
    page.get_by_label("Import JSON file", exact=True).set_input_files({
        "name": "description.json", "mimeType": "application/json", "buffer": json.dumps(exported).encode(),
    })
    expect(page.get_by_label("Canvas name", exact=True)).to_have_value(exported["name"])
    assert export_document(page) == exported


def test_copy_paste_duplicates_box_state_with_offsets_undo_and_sqlite(editor):
    """A leaf paste preserves metadata, gets a fresh title/ID, and is one undo step."""
    page, _context, _record = editor
    page.locator(".outline button").filter(has_text="Background worker").click()
    page.get_by_label("Box description", exact=True).fill("Copied notes")
    page.get_by_label("Collapse description", exact=True).check()
    page.get_by_role("radio", name="Lavender", exact=True).click()
    page.get_by_label("Collapse labels & attributes", exact=True).check()
    before = export_document(page)
    original = next(node for node in before["nodes"] if node["id"] == "worker")
    page.locator(".outline button").filter(has_text="Background worker").click()
    page.keyboard.press("Control+c")
    page.keyboard.press("Control+v")
    expect(page.get_by_label("Element title", exact=True)).to_have_value("Background worker copy")
    first = export_document(page)
    copied = next(node for node in first["nodes"] if node["id"] == "background-worker-copy")
    assert copied == {
        **original, "id": "background-worker-copy", "title": "Background worker copy",
        "position": {"x": original["position"]["x"] + 24, "y": original["position"]["y"] + 24},
    }
    assert first["edges"] == before["edges"]
    page.keyboard.press("Control+v")
    expect(page.locator(".element-id")).to_have_text("ID: background-worker-copy-01")
    second = export_document(page)
    copied_again = next(node for node in second["nodes"] if node["id"] == "background-worker-copy-01")
    assert copied_again["position"] == {
        "x": original["position"]["x"] + 48, "y": original["position"]["y"] + 48,
    }
    page.keyboard.press("Control+z")
    assert export_document(page)["nodes"] == first["nodes"]
    page.keyboard.press("Control+Shift+z")
    assert export_document(page)["nodes"] == second["nodes"]
    saved = save(page)["document"]
    page.reload()
    assert export_document(page) == saved


def test_copy_paste_includes_hidden_children_and_only_internal_arcs(editor):
    """Copying a collapsed parent duplicates its subtree without dangling connections."""
    page, _context, _record = editor
    page.get_by_label("Collapse box Platform", exact=True).click()
    before = export_document(page)
    page.locator(".outline button").filter(has_text="Platform").click()
    page.keyboard.press("Control+c")
    page.keyboard.press("Control+v")
    expect(page.get_by_label("Element title", exact=True)).to_have_value("Platform copy")
    after = export_document(page)
    original_ids = {node["id"] for node in before["nodes"]}
    copies = [node for node in after["nodes"] if node["id"] not in original_ids]
    assert len(copies) == 3
    root = next(node for node in copies if node["title"] == "Platform copy")
    assert root["collapsed"] is True
    gateway = next(node for node in copies if node["title"] == "API gateway")
    worker = next(node for node in copies if node["title"] == "Background worker")
    assert gateway["parent_id"] == worker["parent_id"] == root["id"]
    assert after["edges"][len(before["edges"]):] == [{
        **next(edge for edge in before["edges"] if edge["id"] == "jobs"),
        "id": "queues-work", "source": gateway["id"], "target": worker["id"],
    }]
    expect(page.get_by_test_id(f"box-{root['id']}").get_by_role("img", name="Contains 2 direct child boxes")).to_be_visible()
    expect(page.get_by_test_id(f"box-{gateway['id']}")).to_have_count(0)
    page.get_by_label("Expand box Platform copy", exact=True).click()
    expect(page.get_by_test_id(f"box-{gateway['id']}")).to_be_visible()


def test_node_clipboard_leaves_text_fields_alone_and_clears_on_reload(editor):
    """Text editing keeps browser shortcuts; reloading cannot paste an old canvas snapshot."""
    page, _context, _record = editor
    page.locator(".outline button").filter(has_text="Background worker").click()
    page.keyboard.press("Control+c")
    field = page.get_by_label("Box description", exact=True)
    field.fill("Text clipboard")
    field.press("Control+a")
    field.press("Control+c")
    field.press("End")
    field.press("Control+v")
    expect(field).to_have_value("Text clipboardText clipboard")
    assert len(export_document(page)["nodes"]) == 6
    page.get_by_role("button", name="Reload saved", exact=True).click()
    expect(field).to_have_count(0)
    page.keyboard.press("Control+v")
    assert len(export_document(page)["nodes"]) == 6


def test_jira_link_attribute_uses_clickable_ticket_id_and_preserves_full_url(editor):
    """Ticket links open safely in a new tab while the inspector and storage keep the URL."""
    page, context, _record = editor
    url = "https://jira.example.com/browse/PROJECT-12345?focusedCommentId=42#comment-42"
    page.locator(".outline button").filter(has_text="Background worker").click()
    page.get_by_label("New attribute key", exact=True).fill("link")
    page.get_by_label("New attribute value", exact=True).fill(url)
    page.get_by_role("button", name="Add attribute", exact=True).click()
    box = page.get_by_test_id("box-worker")
    link = box.get_by_role("link", name="PROJECT-12345", exact=True)
    expect(link).to_have_attribute("href", url)
    expect(link).to_have_attribute("title", url)
    expect(link).to_have_attribute("target", "_blank")
    expect(link).to_have_attribute("rel", "noopener noreferrer")
    expect(box.locator(".attribute-chip")).to_have_text("PROJECT-12345")
    expect(page.get_by_label("Attribute link", exact=True)).to_have_value(url)
    page.get_by_role("button", name="Fit view", exact=True).click()
    settle_canvas(page)
    before = export_document(page)
    context.route("https://jira.example.com/**", lambda route: route.fulfill(body="Ticket test"))
    with page.expect_popup() as popup:
        link.click()
    popup.value.wait_for_load_state()
    assert popup.value.url == url
    popup.value.close()
    assert export_document(page) == before
    saved = save(page)["document"]
    page.reload()
    expect(link).to_be_visible()
    assert export_document(page) == saved
    page.locator(".outline button").filter(has_text="Background worker").click()
    expect(page.get_by_label("Attribute link", exact=True)).to_have_value(url)


def test_arc_link_attributes_are_clickable_but_unsafe_schemes_stay_text(editor):
    """The shared renderer supports arc URLs without turning script-like values into links."""
    page, _context, _record = editor
    page.get_by_role("button", name="Edit connection requests", exact=True).click()
    page.get_by_label("New attribute key", exact=True).fill("ticket")
    page.get_by_label("New attribute value", exact=True).fill("https://jira.example.com/issues/TEAM-123456/")
    page.get_by_role("button", name="Add attribute", exact=True).click()
    arc = page.get_by_test_id("arc-request")
    expect(arc.get_by_role("link", name="TEAM-123456", exact=True)).to_be_visible()
    expect(arc.locator(".attribute-chip").filter(has_text="ticket:")).to_have_text("ticket: TEAM-123456")
    page.locator(".outline button").filter(has_text="Background worker").click()
    page.get_by_label("New attribute key", exact=True).fill("link")
    page.get_by_label("New attribute value", exact=True).fill("javascript:alert(1)")
    page.get_by_role("button", name="Add attribute", exact=True).click()
    box = page.get_by_test_id("box-worker")
    expect(box.get_by_role("link")).to_have_count(0)
    expect(box.locator(".attribute-chip")).to_have_text("link: javascript:alert(1)")


@pytest.mark.parametrize("name,value,fill", [
    ("Sage", "teal", "rgb(228, 238, 232)"),
    ("Mist", "blue", "rgb(230, 237, 245)"),
    ("Sand", "amber", "rgb(243, 236, 217)"),
    ("Blush", "rose", "rgb(243, 229, 231)"),
    ("Stone", "slate", "rgb(235, 235, 239)"),
    ("Lavender", "lavender", "rgb(234, 228, 242)"),
    ("Peach", "peach", "rgb(243, 229, 220)"),
    ("Olive", "olive", "rgb(232, 235, 218)"),
    ("Seafoam", "seafoam", "rgb(224, 238, 237)"),
    ("Clay", "clay", "rgb(233, 225, 219)"),
])
def test_muted_fill_colors_render_and_round_trip(editor, name, value, fill):
    """Each swatch colors the box and outline, persists, and survives JSON import/export."""
    page, _context, _record = editor
    outline = page.locator(".outline button").filter(has_text="API gateway")
    outline.click()
    page.get_by_test_id("box-gateway").hover()  # Let the outline's animated pan settle before saving.
    swatch = page.get_by_role("radio", name=name, exact=True)
    expect(page.get_by_role("radiogroup", name="Box fill color").get_by_role("radio")).to_have_count(10)
    swatch.click()
    expect(swatch).to_be_checked()
    expect(swatch).to_have_css("background-color", fill)
    expect(page.get_by_test_id("box-gateway")).to_have_css("background-color", fill)
    expect(outline.locator(".outline-swatch")).to_have_css("background-color", fill)
    saved = save(page)["document"]
    assert next(node for node in saved["nodes"] if node["id"] == "gateway")["color"] == value

    page.reload()
    expect(page.get_by_test_id("box-gateway")).to_have_css("background-color", fill)
    outline.click()
    expect(swatch).to_be_checked()
    exported = export_document(page)
    assert next(node for node in exported["nodes"] if node["id"] == "gateway")["color"] == value
    exported["name"] += "-color-import"
    page.get_by_label("Import JSON file", exact=True).set_input_files({
        "name": "colors.json", "mimeType": "application/json", "buffer": json.dumps(exported).encode(),
    })
    expect(page.get_by_label("Canvas name", exact=True)).to_have_value(exported["name"])
    expect(page.get_by_test_id("box-gateway")).to_have_css("background-color", fill)
    imported = export_document(page)
    assert next(node for node in imported["nodes"] if node["id"] == "gateway")["color"] == value


@pytest.mark.parametrize("width", [1440, 850, 600])
def test_color_picker_fits_two_rows_on_narrow_and_wide_screens(editor, width):
    """All ten choices remain in a compact five-column grid without overflowing the inspector."""
    page, _context, _record = editor
    page.locator(".outline button").filter(has_text="API gateway").click()
    page.set_viewport_size({"width": width, "height": 1000})
    picker = page.get_by_role("radiogroup", name="Box fill color")
    picker.scroll_into_view_if_needed()
    choices = picker.get_by_role("radio")
    expect(choices).to_have_count(10)
    bounds = [choice.bounding_box() for choice in choices.all()]
    assert len({round(box["y"]) for box in bounds}) == 2
    assert len({round(box["x"]) for box in bounds}) == 5
    picker_bounds = picker.bounding_box()
    for box in bounds:
        assert box["width"] >= 30
        assert box["x"] >= picker_bounds["x"]
        assert box["x"] + box["width"] <= picker_bounds["x"] + picker_bounds["width"] + 1


def test_inclusion_is_all_not_exclusive_and_exclusion_is_any(editor):
    """Extra labels are allowed; partial include matches and any excluded label are hidden."""
    page, _context, _record = editor
    page.get_by_label("Include all", exact=True).select_option("backend")
    page.get_by_label("Include all", exact=True).select_option("critical")
    expect(page.get_by_test_id("box-gateway")).to_be_visible()
    expect(page.get_by_test_id("box-worker")).to_have_count(0)
    expect(page.get_by_test_id("box-platform")).to_have_count(0)
    expect(page.locator(".react-flow__node")).to_have_count(1)
    page.get_by_label("Exclude any", exact=True).select_option("async")
    page.get_by_label("Exclude any", exact=True).select_option("team:platform")
    expect(page.locator(".react-flow__node")).to_have_count(0)
    page.get_by_role("button", name="Clear", exact=True).click()
    expect(page.locator(".react-flow__node")).to_have_count(6)
    page.get_by_label("Visible nesting depth", exact=True).select_option("0")
    expect(page.locator(".react-flow__node")).to_have_count(3)
    page.get_by_role("button", name="Clear", exact=True).click()
    page.get_by_label("Collapse box Platform", exact=True).click()
    expect(page.get_by_test_id("box-gateway")).to_have_count(0)
    expect(page.locator(".react-flow__edge")).to_have_count(0)
    page.get_by_label("Expand box Platform", exact=True).click()
    expect(page.get_by_test_id("box-gateway")).to_be_visible()
    page.get_by_label("Toggle labels of API gateway", exact=True).click()
    expect(page.get_by_test_id("box-gateway").locator(".box-labels")).to_have_count(0)
    page.get_by_label("Toggle labels of API gateway", exact=True).click()
    expect(page.get_by_test_id("box-gateway").get_by_text("backend", exact=True)).to_be_visible()


@pytest.mark.parametrize("width", [180, 610])
def test_parent_child_icon_and_count_stay_in_header_when_expanded_or_collapsed(editor, width):
    """A compact parent indicator replaces the footer, with a count separate from −/+."""
    page, context, record = editor
    document = record["document"]
    document["nodes"][0]["size"]["width"] = width
    response = context.request.put(f"{URL}/api/canvases/{record['id']}",
                                   data={"revision": record["revision"], "document": document}, headers=HEADERS)
    assert response.status == 200
    page.reload()
    parent = page.get_by_test_id("box-platform")
    indicator = parent.get_by_role("img", name="Contains 2 direct child boxes", exact=True)
    expect(indicator).to_have_attribute("title", "Contains 2 direct child boxes")
    expect(parent.locator(".children-indicator svg")).to_have_count(1)
    expect(page.get_by_text("Nested boxes", exact=True)).to_have_count(0)
    expect(page.get_by_test_id("box-gateway").locator(".children-indicator")).to_have_count(0)
    for collapsed in [False, True]:
        expect(indicator).to_be_visible()
        toggle = parent.get_by_role("button", name=f"{'Expand' if collapsed else 'Collapse'} box Platform", exact=True)
        expect(toggle).to_have_text("+" if collapsed else "−")
        expect(toggle).to_have_attribute("aria-expanded", "false" if collapsed else "true")
        heading = parent.locator(".box-heading").bounding_box()
        bounds = indicator.bounding_box()
        assert bounds["x"] + bounds["width"] / 2 > heading["x"] + heading["width"] / 2
        assert bounds["x"] + bounds["width"] <= heading["x"] + heading["width"]
        assert bounds["y"] >= heading["y"]
        assert bounds["y"] + bounds["height"] <= heading["y"] + heading["height"]
        toggle.click()
    expect(page.get_by_test_id("box-gateway")).to_be_visible()


def test_child_indicators_track_nested_parent_counts_even_when_children_are_hidden(editor):
    """Nested containers show direct counts, independent of visibility, and lose the icon when childless."""
    page, _context, _record = editor
    page.locator(".outline button").filter(has_text="Background worker").click()
    page.get_by_label("Parent box", exact=True).select_option("gateway")
    parent = page.get_by_test_id("box-platform")
    nested = page.get_by_test_id("box-gateway")
    expect(parent.get_by_role("img", name="Contains 1 direct child box", exact=True)).to_be_visible()
    expect(nested.get_by_role("img", name="Contains 1 direct child box", exact=True)).to_be_visible()
    page.get_by_label("Visible nesting depth", exact=True).select_option("0")
    expect(nested).to_have_count(0)
    expect(parent.get_by_role("img", name="Contains 1 direct child box", exact=True)).to_be_visible()
    page.get_by_role("button", name="Clear", exact=True).click()
    nested.get_by_role("button", name="Collapse box API gateway", exact=True).click()
    expect(page.get_by_test_id("box-worker")).to_have_count(0)
    expect(nested.get_by_role("img", name="Contains 1 direct child box", exact=True)).to_be_visible()
    nested.get_by_role("button", name="Expand box API gateway", exact=True).click()
    page.locator(".outline button").filter(has_text="Background worker").click()
    page.get_by_role("button", name="Delete box", exact=True).click()
    expect(nested.locator(".children-indicator")).to_have_count(0)
    expect(parent.get_by_role("img", name="Contains 1 direct child box", exact=True)).to_be_visible()


def test_existing_canvas_labels_can_be_reused_without_retyping(editor):
    """New labels immediately become reusable choices, without duplicates or lost drafts."""
    page, _context, _record = editor
    page.locator(".outline button").filter(has_text="API gateway").click()
    page.get_by_label("New label", exact=True).fill("shared-review")
    page.get_by_role("button", name="Add label", exact=True).click()
    page.locator(".outline button").filter(has_text="Background worker").click()
    picker = page.get_by_label("Add existing label", exact=True)
    expect(picker.locator('option[value="shared-review"]')).to_have_count(1)
    expect(picker.locator('option[value="backend"]')).to_have_count(0)
    page.get_by_label("New label", exact=True).fill("still-a-new-label")
    picker.select_option("shared-review")
    expect(page.get_by_label("New label", exact=True)).to_have_value("still-a-new-label")
    expect(picker).to_have_value("")
    expect(picker.locator('option[value="shared-review"]')).to_have_count(0)
    page.get_by_role("button", name="Add label", exact=True).click()
    page.get_by_label("New label", exact=True).fill("BACKEND")
    page.get_by_role("button", name="Add label", exact=True).click()
    worker = next(node for node in save(page)["document"]["nodes"] if node["id"] == "worker")
    assert worker["labels"] == ["backend", "async", "shared-review", "still-a-new-label"]
    page.reload()
    page.locator(".outline button").filter(has_text="API gateway").click()
    expect(page.get_by_label("Add existing label", exact=True).locator('option[value="still-a-new-label"]')).to_have_count(1)


def test_existing_label_picker_respects_the_label_limit(editor):
    """Choosing existing labels obeys the same 32-label cap as typing new ones."""
    page, context, record = editor
    document = record["document"]
    next(node for node in document["nodes"] if node["id"] == "gateway")["labels"] = [f"label-{index}" for index in range(32)]
    response = context.request.put(f"{URL}/api/canvases/{record['id']}",
                                   data={"revision": record["revision"], "document": document}, headers=HEADERS)
    assert response.status == 200
    page.reload()
    page.locator(".outline button").filter(has_text="API gateway").click()
    picker = page.get_by_label("Add existing label", exact=True)
    expect(picker).to_be_disabled()
    page.get_by_role("button", name="Remove label label-0", exact=True).click()
    expect(picker).to_be_enabled()
    picker.select_option("frontend")
    expect(picker).to_be_disabled()
    labels = next(node for node in export_document(page)["nodes"] if node["id"] == "gateway")["labels"]
    assert len(labels) == 32
    assert "frontend" in labels


def test_every_box_can_collapse_at_any_depth_without_losing_child_state(editor):
    """Nested and leaf boxes collapse to titles, retaining size, metadata and descendant states."""
    page, _context, _record = editor
    page.locator(".outline button").filter(has_text="Background worker").click()
    page.get_by_label("Parent box", exact=True).select_option("gateway")
    before = export_document(page)
    page.get_by_label("Collapse box Background worker", exact=True).click()
    expect(page.get_by_test_id("box-worker").locator(".box-label-section")).to_have_count(0)
    expect(page.get_by_test_id("box-worker").get_by_text("Background worker", exact=True)).to_be_visible()
    page.locator(".outline button").filter(has_text="API gateway").click()
    page.get_by_label("Collapse labels & attributes", exact=True).check()
    page.get_by_label("Collapse box API gateway", exact=True).click()
    expect(page.get_by_test_id("box-gateway")).to_be_visible()
    expect(page.get_by_test_id("box-worker")).to_have_count(0)
    expect(page.get_by_test_id("box-platform")).to_be_visible()
    page.get_by_label("Collapse box Platform", exact=True).click()
    expect(page.get_by_test_id("box-gateway")).to_have_count(0)
    page.get_by_label("Expand box Platform", exact=True).click()
    expect(page.get_by_label("Expand box API gateway", exact=True)).to_be_visible()
    expect(page.get_by_test_id("box-worker")).to_have_count(0)
    saved = save(page)["document"]
    for node_id in ("gateway", "worker"):
        node = next(node for node in saved["nodes"] if node["id"] == node_id)
        original = next(node for node in before["nodes"] if node["id"] == node_id)
        assert node["collapsed"] is True
        assert node["size"] == original["size"]
        assert node["labels"] == original["labels"]
    page.reload()
    expect(page.get_by_label("Expand box API gateway", exact=True)).to_be_visible()
    page.get_by_label("Expand box API gateway", exact=True).click()
    expect(page.get_by_label("Expand box Background worker", exact=True)).to_be_visible()
    expect(page.get_by_test_id("box-gateway").locator(".box-labels")).to_have_count(0)
    page.get_by_label("Expand box Background worker", exact=True).click()
    expect(page.get_by_test_id("box-worker").locator(".box-labels")).to_be_visible()


def test_fit_contents_shrinks_then_grows_with_children_and_persists(editor):
    """A manually compacted parent can fit expanded children in one undoable, saved action."""
    page, context, record = editor
    document = record["document"]
    gateway = next(node for node in document["nodes"] if node["id"] == "gateway")
    gateway["size"] = {"width": 650, "height": 430}
    gateway["collapsed"] = True
    next(node for node in document["nodes"] if node["id"] == "worker")["collapsed"] = True
    response = context.request.put(f"{URL}/api/canvases/{record['id']}",
                                   data={"revision": record["revision"], "document": document}, headers=HEADERS)
    assert response.status == 200
    page.reload()
    page.locator(".outline button").filter(has_text="Platform").click()
    page.get_by_text("Position & expanded size", exact=True).click()
    page.get_by_label("Box width", exact=True).fill("610")
    page.get_by_label("Box height", exact=True).fill("390")
    page.get_by_role("button", name="Fit to contents", exact=True).click()
    compact = export_document(page)
    assert next(node for node in compact["nodes"] if node["id"] == "platform")["size"] == {"width": 596, "height": 380}

    page.get_by_label("Expand box API gateway", exact=True).click()
    page.get_by_label("Fit box Platform to contents", exact=True).click()
    fitted = export_document(page)
    parent = next(node for node in fitted["nodes"] if node["id"] == "platform")
    assert parent["size"] == {"width": 710, "height": 600}
    originals = {node["id"]: node for node in compact["nodes"]}
    for current in fitted["nodes"]:
        old = originals[current["id"]]
        assert current["position"] == old["position"]
        if current["id"] != "platform":
            assert current["size"] == old["size"]
    page.get_by_role("button", name="Undo", exact=True).click()
    undone = export_document(page)
    assert next(node for node in undone["nodes"] if node["id"] == "platform")["size"] == {"width": 596, "height": 380}
    assert not next(node for node in undone["nodes"] if node["id"] == "gateway")["collapsed"]
    page.get_by_role("button", name="Redo", exact=True).click()
    assert export_document(page)["nodes"] == fitted["nodes"]
    saved = save(page)
    page.reload()
    assert export_document(page)["nodes"] == saved["document"]["nodes"]


def test_fit_contents_ignores_filters_and_requires_an_expanded_container(editor):
    """Temporary label/depth filters do not shrink away hidden boxes or alter collapse state."""
    page, _context, _record = editor
    page.get_by_label("Include all", exact=True).select_option("team:platform")
    page.get_by_label("Visible nesting depth", exact=True).select_option("0")
    page.locator(".outline button").filter(has_text="Platform").click()
    expect(page.locator(".react-flow__node")).to_have_count(1)
    page.get_by_label("Fit box Platform to contents", exact=True).click()
    fitted = export_document(page)
    assert next(node for node in fitted["nodes"] if node["id"] == "platform")["size"] == {"width": 596, "height": 458}
    page.get_by_label("Collapse box Platform", exact=True).click()
    expect(page.get_by_label("Fit box Platform to contents", exact=True)).to_have_count(0)
    expect(page.get_by_role("button", name="Fit to contents", exact=True)).to_be_disabled()
    page.get_by_label("Expand box Platform", exact=True).click()
    expect(page.get_by_role("button", name="Fit to contents", exact=True)).to_be_enabled()
    page.get_by_role("button", name="Clear", exact=True).click()
    expect(page.get_by_test_id("box-worker")).to_be_visible()


def test_manual_corner_resize_stays_small_until_fit_is_requested(editor):
    """Corner resizing permits overflow; fitting contains all children without moving them."""
    page, _context, _record = editor
    page.locator(".outline button").filter(has_text="Platform").click()
    before = export_document(page)
    handle = page.get_by_test_id("box-platform").locator(".react-flow__resize-control.bottom.right.handle")
    handle.hover()
    rect = handle.bounding_box()
    x, y = rect["x"] + rect["width"] / 2, rect["y"] + rect["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x - 80, y - 70, steps=15)
    page.mouse.up()
    small = export_document(page)
    parent = next(node for node in small["nodes"] if node["id"] == "platform")
    assert parent["size"]["width"] < 570
    assert parent["size"]["height"] < 430
    originals = {node["id"]: node for node in before["nodes"]}
    for current in small["nodes"]:
        old = originals[current["id"]]
        assert current["position"] == old["position"]
        if current["id"] != "platform":
            assert current["size"] == old["size"]
    page.get_by_text("Position & expanded size", exact=True).click()
    page.get_by_label("Box width", exact=True).fill("500")
    page.get_by_label("Box height", exact=True).fill("300")
    numeric = export_document(page)
    assert next(node for node in numeric["nodes"] if node["id"] == "platform")["size"] == {"width": 500, "height": 300}
    page.get_by_role("button", name="Undo", exact=True).click()
    page.get_by_role("button", name="Undo", exact=True).click()
    assert export_document(page)["nodes"] == small["nodes"]
    page.get_by_label("Fit box Platform to contents", exact=True).click()
    fitted = export_document(page)
    assert next(node for node in fitted["nodes"] if node["id"] == "platform")["size"] == {"width": 596, "height": 458}
    page.get_by_role("button", name="Undo", exact=True).click()
    assert export_document(page)["nodes"] == small["nodes"]


def test_user_defined_attribute_choice_sets_apply_to_boxes_and_arcs(editor):
    """Users define and assign new enumerated fields without changing code."""
    page, _context, _record = editor
    page.get_by_role("button", name="Attribute choices", exact=True).click()
    page.get_by_role("button", name="+ Define field", exact=True).click()
    page.get_by_label("Field key 4", exact=True).fill("risk")
    page.get_by_label("Allowed values 4", exact=True).fill("high\nmedium\nlow")
    page.get_by_role("button", name="Apply choices", exact=True).click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    page.locator(".outline button").filter(has_text="API gateway").click()
    page.get_by_label("New attribute key", exact=True).fill("risk")
    page.get_by_label("New attribute value", exact=True).select_option("medium")
    page.get_by_role("button", name="Add attribute", exact=True).click()
    expect(page.get_by_label("Attribute risk", exact=True)).to_have_value("medium")
    page.get_by_role("button", name="Edit connection requests", exact=True).click()
    page.get_by_label("Element title", exact=True).fill("fetches data")
    page.get_by_label("New attribute key", exact=True).fill("risk")
    page.get_by_label("New attribute value", exact=True).select_option("high")
    page.get_by_role("button", name="Add attribute", exact=True).click()
    document = save(page)["document"]
    assert document["attribute_definitions"]["risk"] == ["high", "medium", "low"]
    assert next(node for node in document["nodes"] if node["id"] == "gateway")["attributes"]["risk"] == "medium"
    assert document["edges"][0]["attributes"]["risk"] == "high"
    assert document["edges"][0]["title"] == "fetches data"


def test_multi_value_attributes_can_be_defined_assigned_edited_and_roundtripped(editor):
    """Multiple choices work on nodes and arcs, including undo, SQLite, and JSON."""
    page, _context, _record = editor
    page.get_by_role("button", name="Attribute choices", exact=True).click()
    page.get_by_role("button", name="+ Define field", exact=True).click()
    page.get_by_label("Field key 4", exact=True).fill("KPI impact")
    page.get_by_label("Allowed values 4", exact=True).fill("Throughput\nStability\nAvailability")
    page.get_by_label("Allow multiple values 4", exact=True).check()
    page.get_by_role("button", name="Apply choices", exact=True).click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    page.locator(".outline button").filter(has_text="API gateway").click()
    page.get_by_label("New attribute key", exact=True).fill("KPI impact")
    expect(page.get_by_role("button", name="Add attribute", exact=True)).to_be_disabled()
    for option in ["Throughput", "Stability"]:
        page.get_by_label("New attribute value: add value", exact=True).select_option(option)
    page.get_by_role("button", name="Add attribute", exact=True).click()
    group = page.get_by_role("group", name="Attribute kpi impact", exact=True)
    expect(group).to_contain_text("Throughput")
    expect(group).to_contain_text("Stability")
    expect(page.get_by_label("Attribute priority", exact=True)).to_have_value("high")
    page.get_by_label("Attribute kpi impact: add value", exact=True).select_option("Availability")
    page.get_by_role("button", name="Attribute kpi impact: remove Stability", exact=True).click()
    expect(group.get_by_role("button", name="Attribute kpi impact: remove Stability", exact=True)).to_have_count(0)
    page.get_by_role("button", name="Undo", exact=True).click()
    expect(group.get_by_role("button", name="Attribute kpi impact: remove Stability", exact=True)).to_be_visible()
    page.get_by_role("button", name="Redo", exact=True).click()
    expect(group.get_by_role("button", name="Attribute kpi impact: remove Stability", exact=True)).to_have_count(0)
    expect(page.get_by_test_id("box-gateway").locator(".attribute-chip").filter(has_text="kpi impact:")).to_have_text("kpi impact: Throughput, Availability")
    page.get_by_role("button", name="Edit connection requests", exact=True).click()
    page.get_by_label("New attribute key", exact=True).fill("kpi impact")
    for option in ["Stability", "Throughput"]:
        page.get_by_label("New attribute value: add value", exact=True).select_option(option)
    page.get_by_role("button", name="Add attribute", exact=True).click()
    saved = save(page)["document"]
    assert saved["attribute_definitions"]["kpi impact"] == {
        "values": ["Throughput", "Stability", "Availability"], "multiple": True,
    }
    assert next(node for node in saved["nodes"] if node["id"] == "gateway")["attributes"]["kpi impact"] == ["Throughput", "Availability"]
    assert saved["edges"][0]["attributes"]["kpi impact"] == ["Stability", "Throughput"]
    page.reload()
    expect(page.locator(".loading-blocker")).to_have_count(0)
    exported = export_document(page)
    assert exported == saved
    exported["name"] += "-import"
    page.get_by_label("Import JSON file", exact=True).set_input_files({
        "name": "multi-values.json", "mimeType": "application/json", "buffer": json.dumps(exported).encode(),
    })
    expect(page.get_by_label("Canvas name", exact=True)).to_have_value(exported["name"])
    assert export_document(page) == exported


def test_multi_value_definition_changes_do_not_silently_drop_assigned_choices(editor):
    """Removing an in-use choice or disabling multiple values requires reassignment first."""
    page, _context, _record = editor
    page.get_by_role("button", name="Attribute choices", exact=True).click()
    definition = page.locator('.definition-row:has(input[value="kpi"])')
    definition.get_by_role("textbox", name="Allowed values").fill("Throughput\nAvailability")
    page.get_by_role("button", name="Apply choices", exact=True).click()
    expect(page.get_by_role("alert")).to_contain_text("Stability")
    definition.get_by_role("textbox", name="Allowed values").fill("Throughput\nStability\nAvailability")
    definition.get_by_role("checkbox").uncheck()
    page.get_by_role("button", name="Apply choices", exact=True).click()
    expect(page.get_by_role("alert")).to_contain_text("allows only one value")
    page.get_by_role("button", name="Cancel", exact=True).click()
    assert export_document(page)["nodes"][0]["attributes"]["kpi"] == ["Throughput", "Stability"]


def test_removed_multi_value_definition_keeps_editable_freeform_values(editor):
    """Removing choices preserves the list, which remains editable without a definition."""
    page, _context, _record = editor
    page.get_by_role("button", name="Attribute choices", exact=True).click()
    page.get_by_role("button", name="Remove definition kpi", exact=True).click()
    page.get_by_role("button", name="Apply choices", exact=True).click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    page.locator(".outline button").filter(has_text="Platform").click()
    group = page.get_by_role("group", name="Attribute kpi", exact=True)
    expect(group).to_contain_text("Throughput")
    expect(group).to_contain_text("Stability")
    page.get_by_label("Attribute kpi: new value", exact=True).fill("New KPI")
    page.get_by_role("button", name="Attribute kpi: add value", exact=True).click()
    page.get_by_role("button", name="Attribute kpi: remove Stability", exact=True).click()
    assert save(page)["document"]["nodes"][0]["attributes"]["kpi"] == ["Throughput", "New KPI"]
    page.get_by_role("button", name="Attribute kpi: remove Throughput", exact=True).click()
    page.get_by_role("button", name="Attribute kpi: remove New KPI", exact=True).click()
    expect(group).to_have_count(0)
    assert "kpi" not in save(page)["document"]["nodes"][0]["attributes"]


def test_enabling_multiple_values_keeps_existing_single_selections(editor):
    """Existing canvases can opt into multiple selections without replacing current values."""
    page, _context, _record = editor
    page.get_by_role("button", name="Attribute choices", exact=True).click()
    page.locator('.definition-row:has(input[value="priority"])').get_by_role("checkbox").check()
    page.get_by_role("button", name="Apply choices", exact=True).click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    page.locator(".outline button").filter(has_text="API gateway").click()
    expect(page.get_by_role("group", name="Attribute priority", exact=True)).to_contain_text("high")
    page.get_by_label("Attribute priority: add value", exact=True).select_option("low")
    assert next(node for node in save(page)["document"]["nodes"] if node["id"] == "gateway")["attributes"]["priority"] == ["high", "low"]


def test_json_export_import_and_format_example(editor):
    """Export contains hidden data and imports as a new unsaved canvas without loss."""
    page, _context, _record = editor
    page.get_by_label("Include all", exact=True).select_option("critical")
    exported = export_document(page)
    assert len(exported["nodes"]) == 6
    assert exported["filters"]["include"] == ["critical"]
    assert exported["attribute_definitions"]["priority"] == ["high", "medium", "low"]
    exported["name"] += "-import"
    page.get_by_label("Import JSON file", exact=True).set_input_files({
        "name": "roundtrip.json", "mimeType": "application/json", "buffer": json.dumps(exported).encode(),
    })
    expect(page.get_by_label("Canvas name", exact=True)).to_have_value(exported["name"])
    assert export_document(page) == exported
    expect(page.locator(".save-status")).to_contain_text("Unsaved")
    page.get_by_role("button", name="JSON format", exact=True).click()
    example = json.loads(page.get_by_label("Example JSON", exact=True).inner_text())
    assert example["version"] == 1
    assert example["nodes"][0]["color"] == "teal"
    page.get_by_role("button", name="Close JSON format", exact=True).click()
    expect(page.get_by_role("dialog")).to_have_count(0)


def test_dragging_nesting_connections_and_undo(editor):
    """Real pointer drags move boxes; parent editing and connect mode update the graph."""
    page, _context, _record = editor
    page.get_by_role("button", name="Fit view", exact=True).click()
    page.locator(".outline button").filter(has_text="API gateway").click()
    before = export_document(page)
    heading = page.get_by_test_id("box-gateway").locator(".box-heading")
    heading.hover()  # Wait for the outline's animated pan to settle before raw pointer actions.
    rect = heading.bounding_box()
    page.mouse.move(rect["x"] + 40, rect["y"] + 10)
    page.mouse.down()
    page.mouse.move(rect["x"] + 75, rect["y"] + 40, steps=15)
    page.mouse.up()
    moved = export_document(page)
    original = next(node for node in before["nodes"] if node["id"] == "gateway")
    current = next(node for node in moved["nodes"] if node["id"] == "gateway")
    assert current["position"]["x"] > original["position"]["x"] + 10
    assert current["position"]["y"] > original["position"]["y"] + 10
    assert current["parent_id"] == "platform"
    page.get_by_role("button", name="Undo", exact=True).click()
    undone = export_document(page)
    assert next(node for node in undone["nodes"] if node["id"] == "gateway")["position"] == original["position"]

    page.get_by_label("Parent box", exact=True).select_option("")
    assert next(node for node in export_document(page)["nodes"] if node["id"] == "gateway")["parent_id"] is None
    page.get_by_label("Parent box", exact=True).select_option("storage")
    assert next(node for node in export_document(page)["nodes"] if node["id"] == "gateway")["parent_id"] == "storage"
    page.get_by_role("button", name="Fit view", exact=True).click()
    page.get_by_role("button", name="Connect boxes", exact=True).click()
    page.get_by_test_id("box-workspace").locator(".box-heading").click()
    page.get_by_test_id("box-worker").locator(".box-heading").click()
    expect(page.get_by_label("Element title", exact=True)).to_have_value("relates to")
    page.get_by_label("Element title", exact=True).fill("new arc")
    assert len(export_document(page)["edges"]) == 4
    page.get_by_role("button", name="Delete connection", exact=True).click()
    assert len(export_document(page)["edges"]) == 3
    page.get_by_role("button", name="Undo", exact=True).click()
    assert len(export_document(page)["edges"]) == 4


def test_pointer_drop_nests_detaches_and_resizes_boxes(editor):
    """Palette and canvas drag/drop work without relying on the parent selector."""
    page, context, record = editor
    document = record["document"]
    container = next(node for node in document["nodes"] if node["id"] == "platform")
    floating = next(node for node in document["nodes"] if node["id"] == "workspace")
    container.update(title="Container", position={"x": 40, "y": 40}, size={"width": 560, "height": 400})
    floating.update(title="Floating", position={"x": 700, "y": 70}, size={"width": 220, "height": 160}, description="")
    document.update(nodes=[container, floating], edges=[], viewport={"x": 0, "y": 0, "zoom": 0.7})
    response = context.request.put(f"{URL}/api/canvases/{record['id']}",
                                   data={"revision": record["revision"], "document": document}, headers=HEADERS)
    assert response.status == 200
    page.reload()
    expect(page.get_by_test_id("box-workspace")).to_be_visible()
    page.get_by_role("button", name="Fit view", exact=True).click()

    def drag_to_center(box_id, point):
        box = page.get_by_test_id(f"box-{box_id}")
        heading = box.locator(".box-heading")
        heading.hover()
        rect, head = box.bounding_box(), heading.bounding_box()
        start = {"x": head["x"] + 35, "y": head["y"] + 12}
        offset = {"x": rect["x"] + rect["width"] / 2 - start["x"],
                  "y": rect["y"] + rect["height"] / 2 - start["y"]}
        page.mouse.move(start["x"], start["y"])
        page.mouse.down()
        page.mouse.move(point["x"] - offset["x"], point["y"] - offset["y"], steps=20)
        page.mouse.up()

    # Hover stabilizes the animated fit before reading screen coordinates.
    page.get_by_test_id("box-platform").locator(".box-heading").hover()
    rect = page.get_by_test_id("box-platform").bounding_box()
    drag_to_center("workspace", {"x": rect["x"] + rect["width"] * 0.65, "y": rect["y"] + rect["height"] * 0.65})
    nested = next(node for node in export_document(page)["nodes"] if node["id"] == "workspace")
    assert nested["parent_id"] == "platform"
    page.get_by_role("button", name="Undo", exact=True).click()
    assert next(node for node in export_document(page)["nodes"] if node["id"] == "workspace")["parent_id"] is None
    page.get_by_role("button", name="Redo", exact=True).click()
    page.locator(".outline button").filter(has_text="Floating").click()
    handle = page.locator('.react-flow__node[data-id="workspace"] .react-flow__resize-control.bottom.right.handle')
    handle.hover()
    rect = handle.bounding_box()
    page.mouse.move(rect["x"] + rect["width"] / 2, rect["y"] + rect["height"] / 2)
    page.mouse.down()
    page.mouse.move(rect["x"] + 40, rect["y"] + 30, steps=15)
    page.mouse.up()
    resized = next(node for node in export_document(page)["nodes"] if node["id"] == "workspace")
    assert resized["size"]["width"] > nested["size"]["width"] + 20
    assert resized["size"]["height"] > nested["size"]["height"] + 15

    pane = page.locator(".canvas-area").bounding_box()
    drag_to_center("workspace", {"x": pane["x"] + pane["width"] - 120, "y": pane["y"] + pane["height"] - 160})
    assert next(node for node in export_document(page)["nodes"] if node["id"] == "workspace")["parent_id"] is None
    page.locator(".box-palette").drag_to(page.locator(".react-flow__pane"), target_position={"x": 25, "y": 25})
    assert len(export_document(page)["nodes"]) == 3
    page.get_by_role("button", name="Fit view", exact=True).click()
    source = page.locator('.react-flow__node[data-id="workspace"] .react-flow__handle[data-handleid="right"]')
    target = page.locator('.react-flow__node[data-id="platform"] .react-flow__handle[data-handleid="left"]')
    source.drag_to(target)
    edge = export_document(page)["edges"][0]
    assert edge["source"] == "workspace"
    assert edge["target"] == "platform"
    assert edge["source_handle"] == "right"
    assert edge["target_handle"] == "left"


def test_save_conflicts_preserve_work_and_save_copy_recovers(editor):
    """Concurrent tabs cannot silently overwrite a saved record."""
    page, context, record = editor
    other = context.new_page()
    other.on("dialog", lambda dialog: dialog.accept())
    other.goto(URL)
    expect(other.get_by_label("Canvas name", exact=True)).to_have_value(record["name"])
    page.get_by_label("Canvas name", exact=True).fill(record["name"] + "-first")
    save(page)
    other.get_by_label("Canvas name", exact=True).fill(record["name"] + "-second")
    other.get_by_role("button", name="Save", exact=True).click()
    expect(other.get_by_role("alert")).to_contain_text("changed in another tab")
    expect(other.get_by_label("Canvas name", exact=True)).to_have_value(record["name"] + "-second")
    with other.expect_response(lambda response: response.request.method == "POST" and response.url.endswith("/api/canvases")) as response:
        other.get_by_role("button", name="Save copy", exact=True).click()
    assert response.value.status == 201
    assert response.value.json()["id"] != record["id"]
    expect(other.locator(".save-status")).to_contain_text("Saved ·")
    other.close()


def test_edits_during_save_are_not_replaced_by_older_response(editor):
    """An in-flight save records its snapshot while newer browser edits stay dirty."""
    page, context, record = editor
    pending = []

    def delay(route):
        if route.request.method == "PUT":
            pending.append(route)
        else:
            route.continue_()

    page.route("**/api/canvases/*", delay)
    page.get_by_label("Canvas name", exact=True).fill(record["name"] + "-snapshot")
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.locator(".save-status")).to_have_text("Saving…")
    expect(page.get_by_role("button", name="Save", exact=True)).to_have_text("Saving…")
    page.get_by_label("Canvas name", exact=True).fill(record["name"] + "-newer")
    assert len(pending) == 1
    pending[0].continue_()
    expect(page.locator(".save-status")).to_have_text("Unsaved changes")
    expect(page.get_by_role("button", name="Save", exact=True)).to_have_text("Save")
    expect(page.locator(".save-progress-fill")).to_have_count(0)
    expect(page.get_by_label("Canvas name", exact=True)).to_have_value(record["name"] + "-newer")
    assert context.request.get(f"{URL}/api/canvases/{record['id']}").json()["name"] == record["name"] + "-snapshot"
    page.unroute("**/api/canvases/*", delay)
    save(page)


def test_minimap_and_arc_labels_render_above_containers(editor):
    """The overview is populated and custom arc labels remain clickable."""
    page, _context, _record = editor
    page.get_by_role("button", name="Fit view", exact=True).click()
    expect(page.locator(".react-flow__minimap-node")).to_have_count(6)
    page.get_by_role("button", name="Edit connection queues work", exact=True).click()
    expect(page.get_by_label("Element title", exact=True)).to_have_value("queues work")
    expect(page.get_by_test_id("arc-jobs")).to_be_visible()
