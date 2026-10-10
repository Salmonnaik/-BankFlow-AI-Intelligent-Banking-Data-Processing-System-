"""
Unit tests for Safe Model Loader Utility (Member 2 component).
Tests cover:
- Path resolution independent of current working directory
- Graceful handling of missing model files (status reporting, no crash)
- Graceful handling of corrupt/invalid artifact files (no crash)
- Successful loading of valid model artifacts
- Verification that no automatic silent training or fake scoring occurs
"""

import os
import pytest
from pathlib import Path
import pandas as pd
import numpy as np

from src.ml.model_loader import (
    ModelLoadResult,
    resolve_model_path,
    load_payments_isolation_forest,
    load_duration_regressor
)
from src.ml.payments_isolation_forest import PaymentsIsolationForest
from src.ml.duration_regressor import ProcessingDurationRegressor, ProcessingDurationBenchmark


def test_resolve_model_path_cwd_independence(monkeypatch, tmp_path):
    """Verifies that model path resolution is anchored to project root, not cwd."""
    original_cwd = Path.cwd()
    # Change working directory to a temporary location
    monkeypatch.chdir(tmp_path)

    resolved = resolve_model_path(None, "sample_model.joblib")
    assert resolved.name == "sample_model.joblib"
    assert "models" in resolved.parts
    # Must point back to the project repository's models folder, not tmp_path
    assert not str(resolved).startswith(str(tmp_path))

    # Test explicit absolute path
    abs_path = (tmp_path / "custom.joblib").resolve()
    assert resolve_model_path(abs_path, "default.joblib") == abs_path


def test_load_missing_files_graceful():
    """Missing model files return ModelLoadResult with is_available=False without raising exceptions."""
    non_existent_path = "models/non_existent_model_12345.joblib"

    res_iso = load_payments_isolation_forest(non_existent_path)
    assert isinstance(res_iso, ModelLoadResult)
    assert res_iso.is_available is False
    assert res_iso.model is None
    assert "not found" in res_iso.status_message.lower()

    res_reg = load_duration_regressor(non_existent_path)
    assert isinstance(res_reg, ModelLoadResult)
    assert res_reg.is_available is False
    assert res_reg.model is None
    assert "not found" in res_reg.status_message.lower()


def test_load_corrupted_artifact_graceful(tmp_path):
    """Corrupt or non-joblib binary files return is_available=False without crashing."""
    corrupt_file = tmp_path / "corrupt_artifact.joblib"
    corrupt_file.write_bytes(b"INVALID_HEADER_NOT_A_JOBLIB_FILE_GARBAGE_BYTES_123456789")

    res_iso = load_payments_isolation_forest(corrupt_file)
    assert res_iso.is_available is False
    assert res_iso.model is None
    assert "failed to load" in res_iso.status_message.lower()

    res_reg = load_duration_regressor(corrupt_file)
    assert res_reg.is_available is False
    assert res_reg.model is None
    assert "failed to load" in res_reg.status_message.lower()


def test_load_directory_path_graceful(tmp_path):
    """Passing a directory path instead of a file returns is_available=False cleanly."""
    res = load_payments_isolation_forest(tmp_path)
    assert res.is_available is False
    assert res.model is None


def test_load_valid_artifacts_successful(tmp_path):
    """Valid trained artifacts load cleanly and report is_available=True."""
    # 1. Train and save a small valid isolation forest
    df_train = pd.DataFrame({
        "payment_id": [f"PAY_{i}" for i in range(20)],
        "account_number": ["ACC_1", "ACC_2"] * 10,
        "payment_date": ["2024-01-01"] * 20,
        "payment_method": ["wire", "direct debit"] * 10,
        "amount": [100.0, 200.0] * 10,
        "currency": ["USD", "EUR"] * 10,
        "payment_status": ["completed"] * 20
    })
    iso = PaymentsIsolationForest(contamination=0.05, n_estimators=10, random_state=42)
    iso.fit(df_train)
    iso_path = tmp_path / "valid_iso.joblib"
    iso.save(str(iso_path))

    res_iso = load_payments_isolation_forest(iso_path)
    assert res_iso.is_available is True
    assert res_iso.model is not None
    assert isinstance(res_iso.model, PaymentsIsolationForest)
    # Score works
    scored = res_iso.model.score(df_train.head(2))
    assert len(scored) == 2

    # 2. Train and save a small valid duration regressor
    bench_df = ProcessingDurationBenchmark.generate_calibration_data(min_records=10, max_records=50, samples_per_type=5, random_state=42)
    reg = ProcessingDurationRegressor(n_estimators=10, random_state=42)
    reg.fit(bench_df)
    reg_path = tmp_path / "valid_reg.joblib"
    reg.save(str(reg_path))

    res_reg = load_duration_regressor(reg_path)
    assert res_reg.is_available is True
    assert res_reg.model is not None
    assert isinstance(res_reg.model, ProcessingDurationRegressor)
    # Predict works
    preds = res_reg.model.predict(bench_df.head(2))
    assert len(preds) == 2