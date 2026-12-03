import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from mindmap_canvas.app import create_app
from mindmap_canvas.store import Conflict


def test_create_list_load_update_delete(client, headers, document):
    """The public API supports the full saved-canvas lifecycle."""
    response = client.post("/api/canvases", json={"document": document}, headers=headers)
    assert response.status_code == 201
    record = response.json
    assert record["document"] == document
    assert record["revision"] == 1
    canvas_id = record["id"]
    assert client.get("/api/canvases").json["canvases"][0]["node_count"] == 6
    assert client.get(f"/api/canvases/{canvas_id}").json == record

    document["name"] = "Edited canvas"
    updated = client.put(f"/api/canvases/{canvas_id}", json={"revision": 1, "document": document}, headers=headers)
    assert updated.status_code == 200
    assert updated.json["revision"] == 2
    assert updated.json["document"]["name"] == "Edited canvas"
    assert client.delete(f"/api/canvases/{canvas_id}", json={"revision": 2}, headers=headers).status_code == 204
    assert client.get(f"/api/canvases/{canvas_id}").status_code == 404
    assert client.get("/api/canvases").json == {"canvases": []}


def test_saved_canvas_survives_app_restart(app, headers, document):
    """A new application process can read the existing SQLite file."""
    record = app.test_client().post("/api/canvases", json={"document": document}, headers=headers).json
    restarted = create_app({"TESTING": True, "DATABASE": app.config["DATABASE"]})
    assert restarted.test_client().get(f"/api/canvases/{record['id']}").json["document"] == document


def test_multi_value_attributes_survive_save_update_and_app_restart(app, headers, document):
    """SQLite and API validation preserve multi-select definitions on nodes and arcs."""
    client = app.test_client()
    document["edges"][0]["attributes"]["kpi"] = ["Stability", "Availability"]
    record = client.post("/api/canvases", json={"document": document}, headers=headers).json
    path = f"/api/canvases/{record['id']}"
    document["nodes"][0]["attributes"]["kpi"] = ["Throughput", "Availability"]
    updated = client.put(path, json={"revision": record["revision"], "document": document}, headers=headers)
    assert updated.status_code == 200
    restarted = create_app({"TESTING": True, "DATABASE": app.config["DATABASE"]})
    assert restarted.test_client().get(path).json["document"] == document
    exported = json.loads(json.dumps(updated.json["document"]))
    assert client.post("/api/validate", json={"document": exported}, headers=headers).json["document"] == document


def test_description_collapse_state_survives_sqlite_and_restart(app, headers, document):
    """Saving a hidden description preserves both the text and its independent visibility."""
    document["nodes"][0].update(description="Full description", description_collapsed=True)
    record = app.test_client().post("/api/canvases", json={"document": document}, headers=headers).json
    restarted = create_app({"TESTING": True, "DATABASE": app.config["DATABASE"]})
    loaded = restarted.test_client().get(f"/api/canvases/{record['id']}").json
    assert loaded["document"] == document


def test_ticket_link_attribute_preserves_full_url_in_sqlite_and_json(client, headers, document):
    """A compact canvas caption never replaces the persisted ticket URL."""
    url = "https://jira.example.com/browse/PROJECT-12345?focusedCommentId=42#comment-42"
    document["nodes"][0]["attributes"]["link"] = url
    response = client.post("/api/canvases", json={"document": document}, headers=headers)
    assert response.status_code == 201
    loaded = client.get(f"/api/canvases/{response.json['id']}").json["document"]
    assert loaded["nodes"][0]["attributes"]["link"] == url
    assert client.post("/api/validate", json={"document": json.loads(json.dumps(loaded))}, headers=headers).json["document"] == loaded


@pytest.mark.parametrize("color", [
    "teal", "blue", "amber", "rose", "slate", "lavender", "peach", "olive", "seafoam", "clay",
])
def test_muted_fill_colors_survive_save_and_reload(client, headers, document, color):
    """Every offered fill is accepted and retained by SQLite, including the original colors."""
    document["nodes"][0]["color"] = color
    response = client.post("/api/canvases", json={"document": document}, headers=headers)
    assert response.status_code == 201
    record = response.json
    assert record["document"]["nodes"][0]["color"] == color
    loaded = client.get(f"/api/canvases/{record['id']}")
    assert loaded.status_code == 200
    assert loaded.json["document"]["nodes"][0]["color"] == color


def test_stale_edits_and_deletes_do_not_overwrite_newer_work(client, headers, document):
    """Both updates and deletions require the current revision."""
    record = client.post("/api/canvases", json={"document": document}, headers=headers).json
    path = f"/api/canvases/{record['id']}"
    assert client.put(path, json={"revision": 1, "document": document}, headers=headers).status_code == 200
    document["name"] = "Stale edit"
    response = client.put(path, json={"revision": 1, "document": document}, headers=headers)
    assert response.status_code == 409
    assert "another tab" in response.json["error"]
    assert client.delete(path, json={"revision": 1}, headers=headers).status_code == 409
    assert client.get(path).json["document"]["name"] != "Stale edit"


def test_concurrent_updates_only_allow_one_winner(app, document):
    """The SQLite revision check is atomic across simultaneous writers."""
    store = app.extensions["mindmap_store"]
    record = store.create(document)

    def update():
        try:
            return store.update(record["id"], 1, document)["revision"]
        except Conflict:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _index: update(), range(2)))
    assert sorted(results, key=str) == [2, "conflict"]


@pytest.mark.parametrize("method", ["post", "put", "delete"])
def test_mutations_require_editor_header(client, method):
    """Cross-site forms cannot write to the local SQLite database."""
    response = getattr(client, method)("/api/canvases", json={})
    assert response.status_code == 403


@pytest.mark.parametrize("origin", ["https://attacker.example", "http://localhost.attacker.example", "https://localhost", "null"])
def test_cross_origin_mutations_are_rejected(client, headers, document, origin):
    """Even forged editor headers do not bypass an explicit hostile Origin."""
    response = client.post("/api/canvases", json={"document": document}, headers={**headers, "Origin": origin})
    assert response.status_code == 403


def test_same_origin_requests_are_accepted(client, headers, document):
    """The normal browser origin can save a canvas."""
    assert client.post("/api/canvases", json={"document": document}, headers={**headers, "Origin": "http://localhost"}).status_code == 201


def test_untrusted_hosts_are_rejected(client):
    """DNS rebinding to the local app is not accepted by default."""
    assert client.get("/api/health", base_url="http://attacker.example").status_code == 400


def test_example_is_importable_and_validation_does_not_save(client, headers):
    """Inspecting and validating an example never creates a saved record."""
    example = client.get("/api/example").json
    response = client.post("/api/validate", json={"document": example}, headers=headers)
    assert response.status_code == 200
    assert response.json["document"] == example
    assert client.get("/api/canvases").json["canvases"] == []


@pytest.mark.parametrize("data", [[], None, {"document": {}}])
def test_invalid_documents_are_reported_without_saving(client, headers, data):
    """Malformed import/save data gets a visible client error."""
    response = client.post("/api/canvases", data=json.dumps(data), content_type="application/json", headers=headers)
    assert response.status_code == 400
    assert "error" in response.json
    assert client.get("/api/canvases").json["canvases"] == []


def test_oversized_requests_are_rejected(client, headers):
    """The upload limit applies before decoding a huge document."""
    response = client.post("/api/validate", data='{"document":"' + "x" * (4 * 1024 * 1024) + '"}',
                           content_type="application/json", headers=headers)
    assert response.status_code == 413


def test_api_responses_have_security_headers(client):
    """Canvas content cannot opt out of the same-origin security policy."""
    response = client.get("/api/health")
    assert response.json == {"status": "ok"}
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]


def test_built_frontend_can_be_served(app, client, tmp_path):
    """The Python process serves the production UI, not a Node runtime."""
    app.config["FRONTEND_DIST"] = str(tmp_path)
    (tmp_path / "index.html").write_text('<div id="root"></div>')
    response = client.get("/")
    assert response.status_code == 200
    assert b'<div id="root">' in response.data


def test_missing_frontend_build_reports_how_to_build(app, client, tmp_path):
    """Source checkouts give a useful message instead of a blank editor."""
    app.config["FRONTEND_DIST"] = str(tmp_path)
    response = client.get("/")
    assert response.status_code == 503
    assert b"npm run build" in response.data
