"""
Unit tests for Processing Duration Regressor (Member 2 component).
"""

import pytest
import numpy as np
import pandas as pd
from src.ml.duration_regressor import ProcessingDurationRegressor, ProcessingDurationBenchmark


@pytest.fixture
def benchmark_calibration_df():
    """Generates calibration benchmark data matching the workbook specification."""
    return ProcessingDurationBenchmark.generate_calibration_data(
        min_records=10,
        max_records=500,
        samples_per_type=30,
        random_state=42
    )


def test_benchmark_task_measurement():
    """Tests the benchmark measurement harness with a dummy task."""
    dummy_df = pd.DataFrame({"col1": range(100), "col2": ["test"] * 100})
    result = ProcessingDurationBenchmark.measure_task(
        records_df=dummy_df,
        file_type="payments",
        processing_function=lambda df: len(df)
    )
    assert result["records"] == 100
    assert result["file_size"] > 0
    assert result["type"] == "payments"
    assert result["time_sec"] >= 0.0


def test_regressor_fit_and_predict(benchmark_calibration_df):
    """Verifies model training, positive predicted durations, and monotonicity."""
    regressor = ProcessingDurationRegressor(n_estimators=30, random_state=42)
    regressor.fit(benchmark_calibration_df)

    test_input = pd.DataFrame({
        "file_size": [1000, 50000],
        "records": [10, 500],
        "type": ["payments", "payments"]
    })
    preds = regressor.predict(test_input)
    assert len(preds) == 2
    assert (preds >= 0.0).all()
    # More records should take longer to process
    assert preds[1] > preds[0]


def test_regressor_evaluation_metrics(benchmark_calibration_df):
    """Verifies MAE, RMSE, and R2 calculation on test benchmark data."""
    train_df = benchmark_calibration_df.iloc[:40].copy()
    test_df = benchmark_calibration_df.iloc[40:].copy()

    regressor = ProcessingDurationRegressor(n_estimators=30, random_state=42)
    regressor.fit(train_df)

    metrics = regressor.evaluate(test_df)
    assert "MAE" in metrics
    assert "RMSE" in metrics
    assert "R2_score" in metrics
    assert metrics["MAE"] >= 0.0
    assert metrics["RMSE"] >= 0.0


def test_regressor_serialization(benchmark_calibration_df, tmp_path):
    """Verifies that saving and reloading the regressor preserves prediction values."""
    regressor = ProcessingDurationRegressor(n_estimators=30, random_state=42)
    regressor.fit(benchmark_calibration_df)

    test_df = benchmark_calibration_df.head(5)
    orig_preds = regressor.predict(test_df)

    save_path = str(tmp_path / "duration_regressor.joblib")
    regressor.save(save_path)

    loaded_reg = ProcessingDurationRegressor.load(save_path)
    loaded_preds = loaded_reg.predict(test_df)

    assert np.allclose(orig_preds, loaded_preds)


def test_missing_feature_columns_error(benchmark_calibration_df):
    """Assures KeyError is raised if required feature columns are missing."""
    regressor = ProcessingDurationRegressor()
    regressor.fit(benchmark_calibration_df)

    invalid_df = pd.DataFrame({"records": [100]})  # Missing 'file_size' and 'type'
    with pytest.raises(KeyError):
        regressor.predict(invalid_df)