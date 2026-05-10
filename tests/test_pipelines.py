import os
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

os.environ["DATABASE_URL"] = "sqlite:///./test_etl_monitor.db"

from app.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402

TEST_DATABASE_URL = "sqlite:///./test_etl_monitor.db"
test_engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
TestSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)


def override_get_db():
    db = TestSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db


@pytest.fixture(autouse=True)
def reset_db():
    Base.metadata.create_all(bind=test_engine)
    yield
    Base.metadata.drop_all(bind=test_engine)


client = TestClient(app)

PIPELINE_PAYLOAD = {
    "name": "sales_to_warehouse",
    "source_system": "Salesforce",
    "destination_system": "Snowflake",
    "schedule": "daily",
}


def register_pipeline(payload=None):
    return client.post("/pipelines", json=payload or PIPELINE_PAYLOAD)


# ── Register pipeline ─────────────────────────────────────────────────────────

def test_register_pipeline():
    resp = register_pipeline()
    assert resp.status_code == 201
    data = resp.json()
    assert data["name"] == PIPELINE_PAYLOAD["name"]
    assert data["source_system"] == PIPELINE_PAYLOAD["source_system"]
    assert "id" in data
    assert "created_at" in data


def test_register_pipeline_duplicate_name():
    register_pipeline()
    resp = register_pipeline()
    assert resp.status_code == 409


def test_list_pipelines():
    register_pipeline()
    resp = client.get("/pipelines")
    assert resp.status_code == 200
    assert len(resp.json()) == 1


def test_get_pipeline():
    pid = register_pipeline().json()["id"]
    resp = client.get(f"/pipelines/{pid}")
    assert resp.status_code == 200
    assert resp.json()["id"] == pid


def test_get_pipeline_not_found():
    resp = client.get("/pipelines/9999")
    assert resp.status_code == 404


# ── Log runs ──────────────────────────────────────────────────────────────────

def test_log_successful_run():
    pid = register_pipeline().json()["id"]
    resp = client.post(
        f"/pipelines/{pid}/runs",
        json={"status": "success", "rows_processed": 1500, "duration_seconds": 45.2},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["status"] == "success"
    assert data["rows_processed"] == 1500
    assert data["pipeline_id"] == pid


def test_log_failed_run():
    pid = register_pipeline().json()["id"]
    resp = client.post(
        f"/pipelines/{pid}/runs",
        json={"status": "failure", "rows_processed": 0, "error_message": "Connection timeout"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["status"] == "failure"
    assert data["error_message"] == "Connection timeout"


def test_log_run_invalid_status():
    pid = register_pipeline().json()["id"]
    resp = client.post(f"/pipelines/{pid}/runs", json={"status": "unknown"})
    assert resp.status_code == 422


def test_log_run_pipeline_not_found():
    resp = client.post("/pipelines/9999/runs", json={"status": "success"})
    assert resp.status_code == 404


def test_get_run_history():
    pid = register_pipeline().json()["id"]
    client.post(f"/pipelines/{pid}/runs", json={"status": "success"})
    client.post(f"/pipelines/{pid}/runs", json={"status": "failure"})
    resp = client.get(f"/pipelines/{pid}/runs")
    assert resp.status_code == 200
    assert len(resp.json()) == 2


# ── Health endpoint ───────────────────────────────────────────────────────────

def test_health_no_runs():
    pid = register_pipeline().json()["id"]
    resp = client.get(f"/pipelines/{pid}/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_runs"] == 0
    assert data["health_status"] == "critical"


def test_health_all_success():
    pid = register_pipeline().json()["id"]
    for _ in range(5):
        client.post(f"/pipelines/{pid}/runs", json={"status": "success"})
    resp = client.get(f"/pipelines/{pid}/health")
    data = resp.json()
    assert data["success_rate"] == 100.0
    assert data["health_status"] == "healthy"
    assert data["total_runs"] == 5


def test_health_success_rate_calculation():
    pid = register_pipeline().json()["id"]
    # 7 successes, 3 failures → 70 % → degraded
    for _ in range(7):
        client.post(f"/pipelines/{pid}/runs", json={"status": "success"})
    for _ in range(3):
        client.post(f"/pipelines/{pid}/runs", json={"status": "failure"})
    resp = client.get(f"/pipelines/{pid}/health")
    data = resp.json()
    assert data["success_rate"] == 70.0
    assert data["health_status"] == "degraded"
    assert data["last_run_status"] in {"success", "failure"}


def test_health_critical():
    pid = register_pipeline().json()["id"]
    # 1 success, 4 failures → 20 % → critical
    client.post(f"/pipelines/{pid}/runs", json={"status": "success"})
    for _ in range(4):
        client.post(f"/pipelines/{pid}/runs", json={"status": "failure"})
    resp = client.get(f"/pipelines/{pid}/health")
    data = resp.json()
    assert data["success_rate"] == 20.0
    assert data["health_status"] == "critical"


# ── Alerts endpoint ───────────────────────────────────────────────────────────

def test_alerts_returns_failing_pipeline():
    pid = register_pipeline().json()["id"]
    # 2 success, 8 failure over last 10 → 20 % → should alert
    for _ in range(2):
        client.post(f"/pipelines/{pid}/runs", json={"status": "success"})
    for _ in range(8):
        client.post(f"/pipelines/{pid}/runs", json={"status": "failure"})
    resp = client.get("/pipelines/alerts")
    assert resp.status_code == 200
    alerts = resp.json()
    assert any(a["pipeline_id"] == pid for a in alerts)


def test_alerts_excludes_healthy_pipeline():
    pid = register_pipeline().json()["id"]
    for _ in range(10):
        client.post(f"/pipelines/{pid}/runs", json={"status": "success"})
    resp = client.get("/pipelines/alerts")
    alerts = resp.json()
    assert not any(a["pipeline_id"] == pid for a in alerts)


def test_alerts_empty_when_no_pipelines():
    resp = client.get("/pipelines/alerts")
    assert resp.status_code == 200
    assert resp.json() == []


# ── System health ─────────────────────────────────────────────────────────────

def test_system_health():
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
