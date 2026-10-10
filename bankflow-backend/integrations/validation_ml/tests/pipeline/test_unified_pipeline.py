"""
Unit tests for Unified Processing Pipeline (Member 2 component).
Tests cover:
- End-to-end processing on clean Rates batches
- Fatal validation error isolation in invalid_rows while keeping valid_rows
- Non-fatal rule-based anomaly detection flags
- Degraded mode operation when ML models are unavailable or disabled
- Multiple input delivery types: file path, StringIO buffer, in-memory DataFrame
- Rates row-order invariance
- Empty inputs and edge cases
"""

import io
from pathlib import Path
from datetime import date
import pytest
import pandas as pd
import numpy as np

from src.pipeline.unified_pipeline import (
    UnifiedPipeline,
    PipelineDependencies,
    PipelineExecutionResult
)


@pytest.fixture
def clean_rates_df():
    """Generates a clean, valid FX rates batch with buy and sell quotes."""
    return pd.DataFrame([
        {
            "rate_id": "RATE-2024-03-15-01",
            "currency_pair": "USD/EUR",
            "rate_date": "2024-03-15",
            "exchange_rate": 1.0850,
            "rate_type": "buy"
        },
        {
            "rate_id": "RATE-2024-03-15-02",
            "currency_pair": "USD/EUR",
            "rate_date": "2024-03-15",
            "exchange_rate": 1.0800,
            "rate_type": "sell"
        }
    ])


def test_pipeline_rates_clean_batch_success(clean_rates_df):
    """Clean Rates batch should be valid with zero fatal errors and zero warnings."""
    pipeline = UnifiedPipeline(
        reference_date=date(2024, 3, 15),
        enable_ml=False
    )
    result = pipeline.process(
        source=clean_rates_df,
        file_type="rates"
    )

    assert isinstance(result, PipelineExecutionResult)
    assert result.validation_summary["is_valid"] is True
    assert result.validation_summary["valid_records_count"] == 2
    assert result.validation_summary["invalid_records_count"] == 0
    assert len(result.validation_summary["errors"]) == 0
    assert result.rule_anomaly_summary["total_anomalies_flagged"] == 0
    assert result.timing_metrics["actual_duration_sec"] >= 0.0
    assert len(result.data_payload["valid_rows"]) == 2
    assert len(result.data_payload["invalid_rows"]) == 0


def test_pipeline_fatal_validation_isolation(clean_rates_df):
    """Fatal errors must isolate invalid rows into invalid_rows while preserving valid rows."""
    bad_rates = clean_rates_df.copy()
    # Row 1 is invalid (negative rate)
    bad_rates.loc[1, "exchange_rate"] = -5.0

    pipeline = UnifiedPipeline(
        reference_date=date(2024, 3, 15),
        enable_ml=False
    )
    result = pipeline.process(bad_rates, file_type="rates")

    assert result.validation_summary["is_valid"] is False
    assert result.validation_summary["valid_records_count"] == 1
    assert result.validation_summary["invalid_records_count"] == 1
    assert len(result.data_payload["valid_rows"]) == 1
    assert len(result.data_payload["invalid_rows"]) == 1
    assert result.validation_summary["errors"][0]["error_code"] == "INVALID_RATE_NON_POSITIVE"


def test_pipeline_rule_anomalies_flagged(clean_rates_df):
    """Inverted spread (sell > buy) must be flagged in rule_anomaly_summary as non-fatal warning."""
    inverted_rates = clean_rates_df.copy()
    # Sell (1.10) > Buy (1.085)
    inverted_rates.loc[1, "exchange_rate"] = 1.1000

    pipeline = UnifiedPipeline(
        reference_date=date(2024, 3, 15),
        enable_ml=False
    )
    result = pipeline.process(inverted_rates, file_type="rates")

    # Inverted spread is an anomaly warning, not a fatal validation error
    assert result.validation_summary["is_valid"] is True
    assert result.rule_anomaly_summary["total_anomalies_flagged"] > 0
    err_codes = {w["error_code"] for w in result.rule_anomaly_summary["warnings"]}
    assert "R-N8_INVERTED_SPREAD" in err_codes


def test_pipeline_degraded_mode_missing_models(clean_rates_df, tmp_path):
    """When models directory is missing, pipeline executes validation and anomalies safely with status='unavailable'."""
    non_existent_dir = tmp_path / "missing_models_folder"
    pipeline = UnifiedPipeline(
        reference_date=date(2024, 3, 15),
        models_dir=non_existent_dir,
        enable_ml=True
    )
    result = pipeline.process(clean_rates_df, file_type="rates")

    assert result.validation_summary["is_valid"] is True
    assert result.timing_metrics["duration_model_status"] == "unavailable"
    assert result.timing_metrics["predicted_duration_sec"] is None
    assert result.timing_metrics["actual_duration_sec"] >= 0.0


def test_pipeline_input_delivery_types(clean_rates_df, tmp_path):
    """Pipeline must handle Path, CSV file on disk, StringIO buffer, and DataFrame identically."""
    pipeline = UnifiedPipeline(
        reference_date=date(2024, 3, 15),
        enable_ml=False
    )

    # 1. In-memory DataFrame
    res_df = pipeline.process(clean_rates_df, file_type="rates")
    assert res_df.file_metadata["file_name"] == "in_memory_dataframe"

    # 2. Disk CSV file path
    csv_file = tmp_path / "test_rates.csv"
    clean_rates_df.to_csv(csv_file, index=False)
    res_path = pipeline.process(str(csv_file), file_type="rates")
    assert res_path.file_metadata["file_name"] == "test_rates.csv"
    assert res_path.validation_summary["valid_records_count"] == 2

    # 3. StringIO buffer
    buf = io.StringIO(clean_rates_df.to_csv(index=False))
    setattr(buf, "name", "buffer_upload.csv")
    res_buf = pipeline.process(buf, file_type="rates")
    assert res_buf.file_metadata["file_name"] == "buffer_upload.csv"
    assert res_buf.validation_summary["valid_records_count"] == 2


def test_pipeline_rates_order_invariance(clean_rates_df):
    """Inverting the row order in Rates batch must yield identical anomaly results."""
    inverted_rates = clean_rates_df.copy()
    inverted_rates.loc[1, "exchange_rate"] = 1.1000  # sell > buy

    # Order 1: buy first, sell second
    pipeline = UnifiedPipeline(reference_date=date(2024, 3, 15), enable_ml=False)
    res1 = pipeline.process(inverted_rates, file_type="rates")

    # Order 2: sell first, buy second
    reversed_rates = inverted_rates.iloc[::-1].reset_index(drop=True)
    res2 = pipeline.process(reversed_rates, file_type="rates")

    assert res1.rule_anomaly_summary["total_anomalies_flagged"] == res2.rule_anomaly_summary["total_anomalies_flagged"]


def test_pipeline_empty_and_corrupt_inputs():
    """Empty inputs and invalid file types are handled cleanly without unhandled crashes."""
    pipeline = UnifiedPipeline(enable_ml=False)

    # Empty DataFrame
    res_empty = pipeline.process(pd.DataFrame(), file_type="rates")
    assert res_empty.file_metadata["total_records"] == 0
    assert res_empty.validation_summary["is_valid"] is True

    # Invalid file_type argument
    with pytest.raises(ValueError):
        pipeline.process(pd.DataFrame(), file_type="unsupported_type")