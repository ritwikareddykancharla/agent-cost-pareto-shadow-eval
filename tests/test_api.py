from fastapi.testclient import TestClient

from paretoshadow.api import app


def test_health():
    assert TestClient(app).get("/health").json() == {"ok": True}


def test_unknown_results_file_404():
    assert TestClient(app).get("/results/nope").status_code == 404
