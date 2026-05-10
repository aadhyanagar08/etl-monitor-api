from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    Pipeline,
    PipelineRun,
    PipelineCreate,
    PipelineRead,
    PipelineRunCreate,
    PipelineRunRead,
    PipelineHealth,
    AlertEntry,
)

router = APIRouter(prefix="/pipelines", tags=["pipelines"])


def _get_pipeline_or_404(pipeline_id: int, db: Session) -> Pipeline:
    pipeline = db.query(Pipeline).filter(Pipeline.id == pipeline_id).first()
    if not pipeline:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pipeline not found")
    return pipeline


def _compute_health(pipeline: Pipeline, runs: list) -> PipelineHealth:
    total = len(runs)
    if total == 0:
        return PipelineHealth(
            pipeline_id=pipeline.id,
            pipeline_name=pipeline.name,
            total_runs=0,
            success_rate=0.0,
            last_run_status=None,
            last_run_at=None,
            health_status="critical",
        )

    successes = sum(1 for r in runs if r.status == "success")
    success_rate = round((successes / total) * 100, 2)
    last_run = sorted(runs, key=lambda r: r.run_at, reverse=True)[0]

    if success_rate > 80:
        health_status = "healthy"
    elif success_rate >= 50:
        health_status = "degraded"
    else:
        health_status = "critical"

    return PipelineHealth(
        pipeline_id=pipeline.id,
        pipeline_name=pipeline.name,
        total_runs=total,
        success_rate=success_rate,
        last_run_status=last_run.status,
        last_run_at=last_run.run_at,
        health_status=health_status,
    )


@router.post("", response_model=PipelineRead, status_code=status.HTTP_201_CREATED)
def register_pipeline(payload: PipelineCreate, db: Session = Depends(get_db)):
    existing = db.query(Pipeline).filter(Pipeline.name == payload.name).first()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Pipeline name already exists")
    pipeline = Pipeline(**payload.model_dump())
    db.add(pipeline)
    db.commit()
    db.refresh(pipeline)
    return pipeline


@router.get("", response_model=List[PipelineRead])
def list_pipelines(db: Session = Depends(get_db)):
    return db.query(Pipeline).order_by(Pipeline.created_at.desc()).all()


@router.get("/alerts", response_model=List[AlertEntry])
def get_alerts(db: Session = Depends(get_db)):
    pipelines = db.query(Pipeline).all()
    alerts = []
    for pipeline in pipelines:
        recent_runs = (
            db.query(PipelineRun)
            .filter(PipelineRun.pipeline_id == pipeline.id)
            .order_by(PipelineRun.run_at.desc())
            .limit(10)
            .all()
        )
        total = len(recent_runs)
        if total == 0:
            continue
        successes = sum(1 for r in recent_runs if r.status == "success")
        success_rate = round((successes / total) * 100, 2)
        if success_rate < 80:
            alerts.append(
                AlertEntry(
                    pipeline_id=pipeline.id,
                    pipeline_name=pipeline.name,
                    success_rate=success_rate,
                    total_recent_runs=total,
                )
            )
    return alerts


@router.get("/{pipeline_id}", response_model=PipelineRead)
def get_pipeline(pipeline_id: int, db: Session = Depends(get_db)):
    return _get_pipeline_or_404(pipeline_id, db)


@router.post("/{pipeline_id}/runs", response_model=PipelineRunRead, status_code=status.HTTP_201_CREATED)
def log_run(pipeline_id: int, payload: PipelineRunCreate, db: Session = Depends(get_db)):
    _get_pipeline_or_404(pipeline_id, db)
    allowed_statuses = {"success", "failure", "running"}
    if payload.status not in allowed_statuses:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"status must be one of {sorted(allowed_statuses)}",
        )
    run = PipelineRun(pipeline_id=pipeline_id, **payload.model_dump())
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


@router.get("/{pipeline_id}/runs", response_model=List[PipelineRunRead])
def get_runs(pipeline_id: int, db: Session = Depends(get_db)):
    _get_pipeline_or_404(pipeline_id, db)
    return (
        db.query(PipelineRun)
        .filter(PipelineRun.pipeline_id == pipeline_id)
        .order_by(PipelineRun.run_at.desc())
        .all()
    )


@router.get("/{pipeline_id}/health", response_model=PipelineHealth)
def get_health(pipeline_id: int, db: Session = Depends(get_db)):
    pipeline = _get_pipeline_or_404(pipeline_id, db)
    runs = db.query(PipelineRun).filter(PipelineRun.pipeline_id == pipeline_id).all()
    return _compute_health(pipeline, runs)
