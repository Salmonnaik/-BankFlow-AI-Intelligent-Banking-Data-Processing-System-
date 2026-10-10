"""Expose the backend-retained validation and ML project to the API."""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[2]
INTEGRATED_ROOT = BACKEND_ROOT / "integrations" / "validation_ml"
INTEGRATED_SRC_ROOT = INTEGRATED_ROOT / "src"
INTEGRATED_MODELS_DIR = INTEGRATED_ROOT / "models"


def ensure_ml_project_on_path() -> Path:
    """Add the repo root and source tree to Python's import path.

    This is deliberately lightweight and safe to call repeatedly; it only inserts
    paths that are not already present.
    """
    for candidate in (INTEGRATED_ROOT, INTEGRATED_SRC_ROOT):
        if candidate.exists() and str(candidate) not in sys.path:
            sys.path.insert(0, str(candidate))
    return BACKEND_ROOT


def get_ml_project_paths() -> dict[str, Path]:
    ensure_ml_project_on_path()
    return {
        "backend_root": BACKEND_ROOT,
        "integrated_root": INTEGRATED_ROOT,
        "integrated_src_root": INTEGRATED_SRC_ROOT,
        "integrated_models_dir": INTEGRATED_MODELS_DIR,
    }


def get_repo_model_status() -> dict[str, dict[str, object]]:
    """Return a compact status report for the repo-root validation/ML artifacts.

    This keeps the backend aligned with the extracted project without forcing a
    backend rewrite.
    """
    ensure_ml_project_on_path()
    try:
        from src.ml.model_loader import load_duration_regressor, load_payments_isolation_forest
    except Exception as exc:  # pragma: no cover - diagnostic fallback
        return {
            "processing_time": {"available": False, "status": "import_error", "message": str(exc)},
            "anomaly_detection": {"available": False, "status": "import_error", "message": str(exc)},
        }

    duration = load_duration_regressor(INTEGRATED_MODELS_DIR / "duration_regressor.joblib")
    isolation = load_payments_isolation_forest(INTEGRATED_MODELS_DIR / "payments_isolation_forest.joblib")
    return {
        "processing_time": {
            "available": bool(duration.is_available and duration.model is not None),
            "status": duration.status_message,
            "path": str(duration.artifact_path),
        },
        "anomaly_detection": {
            "available": bool(isolation.is_available and isolation.model is not None),
            "status": isolation.status_message,
            "path": str(isolation.artifact_path),
        },
    }
