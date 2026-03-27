"""
Main App
--------
FastAPI application entry point.
On startup: creates DB tables and seeds default workflow configs.
"""
import json
import os
from pathlib import Path
from fastapi import FastAPI
from app.database import init_db, SessionLocal
from app.api.routes import router
from app.models.db_models import WorkflowConfig

app = FastAPI(
    title="Configurable Workflow Decision Platform",
    description="A resilient, auditable, LLM-powered workflow engine for financial decisions.",
    version="1.0.0",
)

app.include_router(router, prefix="/api/v1")


@app.on_event("startup")
def startup():
    init_db()
    _seed_default_configs()


@app.get("/")
def root():
    return {
        "service": "Workflow Decision Platform",
        "version": "1.0.0",
        "docs": "/docs",
        "health": "ok"
    }


def _seed_default_configs():
    """Load all JSON configs from workflow_configs/ into the DB on first run."""
    configs_dir = Path(__file__).parent / "workflow_configs"
    db = SessionLocal()
    try:
        for config_file in configs_dir.glob("*.json"):
            with open(config_file) as f:
                data = json.load(f)
            config_id = data["id"]
            if not db.query(WorkflowConfig).filter_by(id=config_id).first():
                record = WorkflowConfig(
                    id=config_id,
                    name=data["name"],
                    version=data.get("version", "1.0"),
                    config=data,
                )
                db.add(record)
        db.commit()
    finally:
        db.close()
