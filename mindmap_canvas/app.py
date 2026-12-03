"""Same-origin Flask API and the bundled canvas editor."""

import json
import os
import sqlite3
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException

from .document import object_value, validate_document
from .store import Conflict, NotFound, Store

ROOT = Path(__file__).resolve().parent


def create_app(config=None):
    app = Flask(__name__, static_folder=None)
    app.config.from_mapping(
        DATABASE=os.environ.get("MINDMAP_DATABASE", str(ROOT / "instance" / "canvases.sqlite3")),
        FRONTEND_DIST=str(ROOT / "frontend" / "dist"),
        MAX_CONTENT_LENGTH=4 * 1024 * 1024,
        TRUSTED_HOSTS=os.environ.get("MINDMAP_TRUSTED_HOSTS", "localhost,127.0.0.1,[::1]").split(","),
    )
    if config:
        app.config.update(config)
    store = Store(app.config["DATABASE"])
    app.extensions["mindmap_store"] = store

    @app.before_request
    def same_origin_mutations():
        if request.method in {"POST", "PUT", "DELETE", "PATCH"}:
            origin = request.headers.get("Origin")
            if (
                request.headers.get("X-Requested-With") != "mindmap-canvas"
                or not request.is_json
                or (origin and urlsplit(origin).netloc != request.host)
                or (origin and urlsplit(origin).scheme != request.scheme)
            ):
                return jsonify(error="Use a same-origin JSON request from the canvas editor."), 403

    @app.after_request
    def security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; connect-src 'self'; font-src 'self'; "
            "frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'"
        )
        response.headers["Cache-Control"] = "no-store" if request.path.startswith("/api/") else "no-cache"
        return response

    @app.errorhandler(ValueError)
    def invalid(error):
        return jsonify(error=str(error)), 400

    @app.errorhandler(NotFound)
    def missing(_error):
        return jsonify(error="This saved canvas no longer exists."), 404

    @app.errorhandler(Conflict)
    def conflict(_error):
        return jsonify(error="This canvas changed in another tab. Reload it, or save your work as a copy."), 409

    @app.errorhandler(sqlite3.OperationalError)
    def database_unavailable(error):
        app.logger.exception("SQLite unavailable", exc_info=error)
        return jsonify(error="The database is temporarily unavailable. Your unsaved edits are still in the browser."), 503

    @app.errorhandler(HTTPException)
    def http_error(error):
        if request.path.startswith("/api/"):
            return jsonify(error=error.description), error.code
        return error

    def body(keys):
        return object_value(request.get_json(), "request", keys)

    def revision(value):
        if type(value) is not int or value < 1:
            raise ValueError("revision must be a positive integer from the loaded canvas.")
        return value

    @app.get("/api/health")
    def health():
        with store.connect() as connection:
            connection.execute("SELECT 1 FROM canvases LIMIT 1").fetchone()
        return jsonify(status="ok")

    @app.get("/api/example")
    def example():
        return jsonify(validate_document(json.loads((ROOT / "example.json").read_text())))

    @app.post("/api/validate")
    def validate():
        return jsonify(document=validate_document(body({"document"}).get("document")))

    @app.get("/api/canvases")
    def list_canvases():
        return jsonify(canvases=store.list())

    @app.post("/api/canvases")
    def create_canvas():
        document = validate_document(body({"document"}).get("document"))
        return jsonify(store.create(document)), 201

    @app.get("/api/canvases/<canvas_id>")
    def get_canvas(canvas_id):
        return jsonify(store.get(canvas_id))

    @app.put("/api/canvases/<canvas_id>")
    def update_canvas(canvas_id):
        data = body({"document", "revision"})
        return jsonify(store.update(canvas_id, revision(data.get("revision")), validate_document(data.get("document"))))

    @app.delete("/api/canvases/<canvas_id>")
    def delete_canvas(canvas_id):
        store.delete(canvas_id, revision(body({"revision"}).get("revision")))
        return "", 204

    @app.get("/")
    def index():
        dist = Path(app.config["FRONTEND_DIST"])
        if not (dist / "index.html").is_file():
            return "Build the frontend first: cd mindmap_canvas/frontend && npm ci && npm run build", 503
        return send_from_directory(dist, "index.html")

    @app.get("/assets/<path:filename>")
    def assets(filename):
        return send_from_directory(Path(app.config["FRONTEND_DIST"]) / "assets", filename)

    @app.get("/favicon.ico")
    def favicon():
        return "", 204

    return app
