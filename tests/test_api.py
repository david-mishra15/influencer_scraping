from fastapi.testclient import TestClient

from api.main import app


def test_health_check() -> None:
    response = TestClient(app).get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_search_dry_run_generates_queries_without_provider_call() -> None:
    response = TestClient(app).get("/api/v1/search?execute=false&query_limit=2")

    assert response.status_code == 200
    body = response.json()
    assert len(body["generated_queries"]) == 2
    assert body["discovered_urls"] == []
    assert body["enqueued_count"] == 0
