from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, Float, DateTime, ForeignKey, Text
from sqlalchemy.orm import relationship
from pydantic import BaseModel
from typing import Optional

from app.database import Base


# SQLAlchemy ORM models

class Pipeline(Base):
    __tablename__ = "pipelines"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, nullable=False, index=True)
    source_system = Column(String, nullable=False)
    destination_system = Column(String, nullable=False)
    schedule = Column(String, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    runs = relationship("PipelineRun", back_populates="pipeline", cascade="all, delete-orphan")


class PipelineRun(Base):
    __tablename__ = "pipeline_runs"

    id = Column(Integer, primary_key=True, index=True)
    pipeline_id = Column(Integer, ForeignKey("pipelines.id"), nullable=False)
    status = Column(String, nullable=False)  # success | failure | running
    rows_processed = Column(Integer, default=0)
    duration_seconds = Column(Float, default=0.0)
    error_message = Column(Text, nullable=True)
    run_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    pipeline = relationship("Pipeline", back_populates="runs")


# Pydantic schemas

class PipelineCreate(BaseModel):
    name: str
    source_system: str
    destination_system: str
    schedule: str


class PipelineRead(BaseModel):
    id: int
    name: str
    source_system: str
    destination_system: str
    schedule: str
    created_at: datetime

    model_config = {"from_attributes": True}


class PipelineRunCreate(BaseModel):
    status: str
    rows_processed: int = 0
    duration_seconds: float = 0.0
    error_message: Optional[str] = None


class PipelineRunRead(BaseModel):
    id: int
    pipeline_id: int
    status: str
    rows_processed: int
    duration_seconds: float
    error_message: Optional[str]
    run_at: datetime

    model_config = {"from_attributes": True}


class PipelineHealth(BaseModel):
    pipeline_id: int
    pipeline_name: str
    total_runs: int
    success_rate: float
    last_run_status: Optional[str]
    last_run_at: Optional[datetime]
    health_status: str  # healthy | degraded | critical


class AlertEntry(BaseModel):
    pipeline_id: int
    pipeline_name: str
    success_rate: float
    total_recent_runs: int
