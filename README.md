# etl-monitor-api

A production-style REST API for monitoring the health of ETL pipelines. Register pipelines, log run results, query success rates, and receive alerts when pipelines degrade.

## Tech Stack

| Layer | Technology |
|---|---|
| Framework | FastAPI 0.111 |
| ORM | SQLAlchemy 2.0 |
| Database | SQLite (swappable via `DATABASE_URL`) |
| Validation | Pydantic v2 |
| Server | Uvicorn |
| Tests | pytest + FastAPI TestClient |
| CI | GitHub Actions |
| Container | Docker / docker-compose |

---

## Endpoints

### System

#### `GET /health`
```bash
curl http://localhost:8000/health
# {"status":"ok"}
```

---

### Pipelines

#### `POST /pipelines` — Register a pipeline
```bash
curl -X POST http://localhost:8000/pipelines \
  -H "Content-Type: application/json" \
  -d '{
    "name": "sales_to_warehouse",
    "source_system": "Salesforce",
    "destination_system": "Snowflake",
    "schedule": "daily"
  }'
```

#### `GET /pipelines` — List all pipelines
```bash
curl http://localhost:8000/pipelines
```

#### `GET /pipelines/{id}` — Get pipeline details
```bash
curl http://localhost:8000/pipelines/1
```

---

### Pipeline Runs

#### `POST /pipelines/{id}/runs` — Log a run result
```bash
# Successful run
curl -X POST http://localhost:8000/pipelines/1/runs \
  -H "Content-Type: application/json" \
  -d '{"status": "success", "rows_processed": 25000, "duration_seconds": 120.5}'

# Failed run
curl -X POST http://localhost:8000/pipelines/1/runs \
  -H "Content-Type: application/json" \
  -d '{"status": "failure", "rows_processed": 0, "error_message": "DB connection timeout"}'
```
`status` must be one of: `success`, `failure`, `running`.

#### `GET /pipelines/{id}/runs` — Run history
```bash
curl http://localhost:8000/pipelines/1/runs
```

---

### Health & Alerts

#### `GET /pipelines/{id}/health` — Pipeline health summary
```bash
curl http://localhost:8000/pipelines/1/health
```
Response:
```json
{
  "pipeline_id": 1,
  "pipeline_name": "sales_to_warehouse",
  "total_runs": 20,
  "success_rate": 85.0,
  "last_run_status": "success",
  "last_run_at": "2024-05-01T10:00:00Z",
  "health_status": "healthy"
}
```

| `health_status` | Condition |
|---|---|
| `healthy` | success rate > 80 % |
| `degraded` | success rate 50 – 80 % |
| `critical` | success rate < 50 % |

#### `GET /pipelines/alerts` — All pipelines below 80 % success in last 10 runs
```bash
curl http://localhost:8000/pipelines/alerts
```

---

## Live Integration

This API is actively monitoring a real ELT pipeline: the [Pharma FDA FAERS pipeline](https://github.com/aadhyanagar08/pharma-pipeline-snowflake), which ingests adverse event data from the FDA FAERS dataset into Snowflake.

- **Live health endpoint:** [https://etl-monitor-api.onrender.com/pipelines/1/health](https://etl-monitor-api.onrender.com/pipelines/1/health)

Run data is logged automatically on every GitHub Actions push via [monitoring/etl_reporter.py](monitoring/etl_reporter.py), keeping the health record up to date without any manual intervention.

---

## Running with Docker

```bash
# Build and start
docker-compose up --build

# API is available at http://localhost:8000
# Interactive docs at http://localhost:8000/docs
```

The `docker-compose.yml` mounts the project directory and runs Uvicorn with `--reload` for development.

---

## Running Locally

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

uvicorn app.main:app --reload
# API at http://localhost:8000
```

---

## Running Tests

```bash
pip install -r requirements.txt
pytest tests/ -v
```

Tests use an isolated SQLite database (`test_etl_monitor.db`) that is created fresh and torn down for each test, so they are fully independent and repeatable.

---

## Architecture Decisions

**SQLite + SQLAlchemy ORM** — SQLite requires zero infrastructure for local development and CI. The `DATABASE_URL` environment variable makes it trivial to swap in Postgres for production without changing application code.

**Separate test database** — The `DATABASE_URL` env var is patched before any app imports in `tests/test_pipelines.py`, and `app.dependency_overrides` replaces the DB session, so tests never touch the dev database and each test starts from a blank schema.

**`/pipelines/alerts` before `/{id}` in router** — FastAPI matches routes in declaration order. The `/alerts` literal path is registered before `/{pipeline_id}` so it isn't accidentally captured as an integer route.

**Health thresholds computed over all runs** — `/health` uses the full run history; `/alerts` uses only the last 10 runs. This mirrors how ops teams think: overall SLO vs. recent trend.

**Pydantic v2 `model_config`** — Uses `model_config = {"from_attributes": True}` (the v2 equivalent of `orm_mode`) so SQLAlchemy ORM instances serialize directly into response models.
