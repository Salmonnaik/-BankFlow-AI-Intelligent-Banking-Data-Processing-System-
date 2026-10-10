"""
BankFlow-AI Safe Model Loader Utility
Component: Member 2 Responsibility
Safely loads serialized ML model artifacts:
- Robust path resolution anchored to project root (independent of current working directory)
- Existence checks and corrupt artifact error handling
- Non-fatal failure reporting via ModelLoadResult without crashing the backend
- No automatic silent training or fake prediction fabrication
"""

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional, Union

from src.ml.payments_isolation_forest import PaymentsIsolationForest
from src.ml.duration_regressor import ProcessingDurationRegressor

logger = logging.getLogger(__name__)


@dataclass
class ModelLoadResult:
    """Encapsulates model artifact loading status without raising unhandled exceptions."""
    model: Optional[Any]
    is_available: bool
    status_message: str
    artifact_path: Path


def resolve_model_path(
    model_path: Optional[Union[str, Path]],
    default_filename: str
) -> Path:
    """
    Resolves an artifact path anchored to the project root.
    Eliminates reliance on the terminal's current working directory.
    """
    # Project root is two levels up from src/ml/ (i.e., repo root)
    project_root = Path(__file__).resolve().parents[2]
    default_models_dir = project_root / "models"

    if model_path is None:
        return (default_models_dir / default_filename).resolve()

    p = Path(model_path)
    if p.is_absolute():
        return p.resolve()
    return (project_root / p).resolve()


def load_payments_isolation_forest(
    model_path: Optional[Union[str, Path]] = None
) -> ModelLoadResult:
    """
    Safely loads the Payments Isolation Forest model artifact.
    Returns ModelLoadResult with is_available=False if missing or corrupt.
    Never auto-trains silently or raises unhandled exceptions.
    """
    resolved_path = resolve_model_path(model_path, "payments_isolation_forest.joblib")

    if not resolved_path.exists():
        msg = f"Model artifact not found at: {resolved_path}"
        logger.warning(msg)
        return ModelLoadResult(
            model=None,
            is_available=False,
            status_message=msg,
            artifact_path=resolved_path
        )

    if not resolved_path.is_file():
        msg = f"Path is not a valid file: {resolved_path}"
        logger.warning(msg)
        return ModelLoadResult(
            model=None,
            is_available=False,
            status_message=msg,
            artifact_path=resolved_path
        )

    try:
        model = PaymentsIsolationForest.load(str(resolved_path))
        return ModelLoadResult(
            model=model,
            is_available=True,
            status_message="Payments Isolation Forest model loaded successfully.",
            artifact_path=resolved_path
        )
    except Exception as e:
        msg = f"Failed to load Payments Isolation Forest from {resolved_path}: {type(e).__name__} - {e}"
        logger.error(msg)
        return ModelLoadResult(
            model=None,
            is_available=False,
            status_message=msg,
            artifact_path=resolved_path
        )


def load_duration_regressor(
    model_path: Optional[Union[str, Path]] = None
) -> ModelLoadResult:
    """
    Safely loads the Processing Duration Regressor artifact.
    Returns ModelLoadResult with is_available=False if missing or corrupt.
    Never auto-trains silently or raises unhandled exceptions.
    """
    resolved_path = resolve_model_path(model_path, "duration_regressor.joblib")

    if not resolved_path.exists():
        msg = f"Regressor artifact not found at: {resolved_path}"
        logger.warning(msg)
        return ModelLoadResult(
            model=None,
            is_available=False,
            status_message=msg,
            artifact_path=resolved_path
        )

    if not resolved_path.is_file():
        msg = f"Path is not a valid file: {resolved_path}"
        logger.warning(msg)
        return ModelLoadResult(
            model=None,
            is_available=False,
            status_message=msg,
            artifact_path=resolved_path
        )

    try:
        model = ProcessingDurationRegressor.load(str(resolved_path))
        return ModelLoadResult(
            model=model,
            is_available=True,
            status_message="Processing Duration Regressor loaded successfully.",
            artifact_path=resolved_path
        )
    except Exception as e:
        msg = f"Failed to load Duration Regressor from {resolved_path}: {type(e).__name__} - {e}"
        logger.error(msg)
        return ModelLoadResult(
            model=None,
            is_available=False,
            status_message=msg,
            artifact_path=resolved_path
        )