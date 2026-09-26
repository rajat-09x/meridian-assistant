from fastapi.testclient import TestClient

from app.llm.mock import MockLLMProvider
from app.main import create_app


def test_serves_built_ui_at_root(settings, tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<!doctype html><title>Meridian demo</title>")
    app = create_app(settings.model_copy(update={"ui_dist_path": str(dist)}), MockLLMProvider())

    with TestClient(app) as client:
        assert "Meridian demo" in client.get("/").text
        assert client.get("/health").json() == {"status": "ok"}
        assert client.get("/docs").status_code == 200
        assert client.get("/customers").json() == []


def test_root_is_404_without_a_build(settings, tmp_path):
    missing = str(tmp_path / "missing")
    app = create_app(settings.model_copy(update={"ui_dist_path": missing}), MockLLMProvider())

    with TestClient(app) as client:
        assert client.get("/").status_code == 404
