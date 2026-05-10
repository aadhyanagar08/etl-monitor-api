from fastapi import FastAPI
from app.database import engine, Base
from app.routes.pipelines import router as pipelines_router

Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="ETL Monitor API",
    description="Monitor the health of your ETL pipelines — register pipelines, log runs, and track success rates.",
    version="1.0.0",
)

app.include_router(pipelines_router)


@app.get("/health", tags=["system"])
def health_check():
    return {"status": "ok"}
