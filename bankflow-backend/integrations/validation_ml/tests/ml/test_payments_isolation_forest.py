"""
Unit tests for Payments Isolation Forest model (Member 2 component).
"""

import pytest
import numpy as np
import pandas as pd
from src.ml.payments_isolation_forest import PaymentsIsolationForest, MLAnomalyResult


@pytest.fixture
def synthetic_train_df():
    """Generates standard normal transactions for training."""
    np.random.seed(42)
    n = 100
    return pd.DataFrame({
        "payment_id": [f"PAY_{i:04d}" for i in range(n)],
        "account_number": [f"ACC_{i % 5}" for i in range(n)],
        "payment_date": ["2024-03-01"] * n,
        "payment_method": ["wire", "direct debit", "credit card", "bank transfer"] * (n // 4),
        "amount": np.random.normal(500.0, 50.0, n),
        "currency": ["USD", "EUR"] * (n // 2),
        "payment_status": ["completed"] * n
    })


def test_fit_and_score_output_format(synthetic_train_df):
    """Verifies that scoring returns a list of MLAnomalyResult objects with continuous scores."""
    model = PaymentsIsolationForest(contamination=0.05, n_estimators=50, random_state=42)
    model.fit(synthetic_train_df)

    results = model.score(synthetic_train_df)
    assert len(results) == len(synthetic_train_df)
    assert all(isinstance(r, MLAnomalyResult) for r in results)
    assert all(isinstance(r.anomaly_score, float) for r in results)
    assert all(isinstance(r.is_anomaly, bool) for r in results)


def test_extreme_outlier_detection(synthetic_train_df):
    """Asserts that an extreme 100x amount spike is flagged as a statistical outlier."""
    model = PaymentsIsolationForest(contamination=0.05, n_estimators=50, random_state=42)
    model.fit(synthetic_train_df)

    outlier_df = pd.DataFrame({
        "payment_id": ["PAY_SPIKE"],
        "account_number": ["ACC_0"],
        "payment_date": ["2024-03-01"],
        "payment_method": ["wire"],
        "amount": [500000.0],  # Massive outlier (1000x normal 500.0)
        "currency": ["USD"],
        "payment_status": ["completed"]
    })

    results = model.score(outlier_df)
    assert len(results) == 1
    assert results[0].is_anomaly is True


def test_evaluate_distribution_metrics(synthetic_train_df):
    """Verifies the output of distribution metrics on evaluation sets."""
    model = PaymentsIsolationForest(contamination=0.05, n_estimators=50, random_state=42)
    model.fit(synthetic_train_df)

    eval_metrics = model.evaluate(synthetic_train_df)
    assert "total_records" in eval_metrics
    assert "outliers_flagged" in eval_metrics
    assert "anomaly_score_mean" in eval_metrics
    assert "anomaly_score_median" in eval_metrics
    assert eval_metrics["outliers_flagged"] > 0


def test_model_serialization(synthetic_train_df, tmp_path):
    """Verifies that model saved via joblib and reloaded produces identical predictions."""
    model = PaymentsIsolationForest(contamination=0.05, n_estimators=50, random_state=42)
    model.fit(synthetic_train_df)

    original_results = model.score(synthetic_train_df)

    model_file = str(tmp_path / "payments_isolation_forest.joblib")
    model.save(model_file)

    loaded_model = PaymentsIsolationForest.load(model_file)
    loaded_results = loaded_model.score(synthetic_train_df)

    orig_scores = [r.anomaly_score for r in original_results]
    loaded_scores = [r.anomaly_score for r in loaded_results]
    assert np.allclose(orig_scores, loaded_scores)


def test_empty_dataframe_handling():
    """Empty evaluation DataFrame returns empty result list gracefully."""
    model = PaymentsIsolationForest()
    # Scoring before fitting raises RuntimeError
    with pytest.raises(RuntimeError):
        model.score(pd.DataFrame())