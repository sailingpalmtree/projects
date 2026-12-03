import json
from pathlib import Path

import pytest

from mindmap_canvas.app import create_app
from mindmap_canvas.document import validate_document


@pytest.fixture
def document():
    return validate_document(json.loads((Path(__file__).parents[1] / "example.json").read_text()))


@pytest.fixture
def app(tmp_path):
    return create_app({"TESTING": True, "DATABASE": str(tmp_path / "canvases.sqlite3")})


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def headers():
    return {"X-Requested-With": "mindmap-canvas"}
