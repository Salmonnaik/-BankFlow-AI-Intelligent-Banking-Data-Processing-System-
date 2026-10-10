import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import auth, batches, files, insights, review, ws
from app.core.config import settings
from app.core.db import init_db
from app.core.errors import install_error_handlers
from app.seed import seed_demo_users
from app.services.integration_bridge import ensure_ml_project_on_path
from app.services.correction_jobs import resume_correction_jobs
from app.services.processing import manager
from app.services.realtime import hub

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    ensure_ml_project_on_path()
    Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)
    await init_db()  # create_all is fine for dev; use Alembic migrations for production schema changes
    await seed_demo_users()
    await manager.start(settings.worker_concurrency)
    await resume_correction_jobs()
    yield
    await manager.stop()


app = FastAPI(title=settings.app_name, version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept"],
)
install_error_handlers(app)

for r in (auth.router, batches.router, files.router, review.router, insights.router):
    app.include_router(r, prefix="/api")
app.include_router(ws.router)


@app.get("/api/health", tags=["system"])
async def health() -> dict:
    return {
        "status": "ok",
        "workers": settings.worker_concurrency,
        "queue_depth": manager.queue_depth,
        "active_files": len(manager.active),
        "websocket_clients": hub.count,
    }
