"""
Unit tests for feature engineering and chronological splitting (Member 2 component).
"""

import pytest
import numpy as np
import pandas as pd
from src.ml.feature_engineering import chronological_split, PaymentsFeaturePipeline


@pytest.fixture
def sample_payments_df():
    """Generates a sequential test DataFrame of payment records."""
    dates = [
        "2024-01-01", "2024-01-05", "2024-01-10", "2024-01-15", "2024-01-20",
        "2024-02-01", "2024-02-10", "2024-02-15", "2024-02-20", "2024-02-25",
        "2024-03-01", "2024-03-05", "2024-03-10", "2024-03-15", "2024-03-20",
        "2024-04-01", "2024-04-10", "2024-04-15", "2024-04-20", "2024-04-25"
    ]
    return pd.DataFrame({
        "payment_id": [f"PAY_{i:03d}" for i in range(len(dates))],
        "account_number": ["ACC_1", "ACC_2", "ACC_1", "ACC_3"] * 5,
        "payment_date": dates,
        "payment_method": ["wire", "direct debit", "credit card", "bank transfer"] * 5,
        "amount": [100.0 * (i + 1) for i in range(len(dates))],
        "currency": ["USD", "EUR", "INR", "USD"] * 5,
        "payment_status": ["completed", "completed", "pending", "completed"] * 5
    })


def test_chronological_split_ratios_and_leakage(sample_payments_df):
    """Verifies 70/15/15 split sizes and guarantees zero temporal data leakage."""
    train_df, val_df, test_df = chronological_split(
        sample_payments_df,
        date_column="payment_date",
        train_ratio=0.70,
        val_ratio=0.15,
        test_ratio=0.15
    )
    n = len(sample_payments_df)
    assert len(train_df) == int(n * 0.70)
    assert len(val_df) == int(n * 0.15)
    assert len(test_df) == n - len(train_df) - len(val_df)

    # Asserts no temporal leakage
    max_train_date = pd.to_datetime(train_df["payment_date"]).max()
    min_val_date = pd.to_datetime(val_df["payment_date"]).min()
    max_val_date = pd.to_datetime(val_df["payment_date"]).max()
    min_test_date = pd.to_datetime(test_df["payment_date"]).min()

    assert max_train_date <= min_val_date
    assert max_val_date <= min_test_date


def test_chronological_split_invalid_inputs(sample_payments_df):
    """Ensures input validation handles errors cleanly."""
    with pytest.raises(ValueError):
        chronological_split(pd.DataFrame())

    with pytest.raises(KeyError):
        chronological_split(sample_payments_df, date_column="missing_date")

    with pytest.raises(ValueError):
        chronological_split(sample_payments_df, train_ratio=0.5, val_ratio=0.2, test_ratio=0.1)


def test_payments_feature_pipeline_fit_transform(sample_payments_df):
    """Verifies that the feature pipeline extracts both numerical and categorical features."""
    pipeline = PaymentsFeaturePipeline()
    X_train = pipeline.fit_transform(sample_payments_df)

    assert isinstance(X_train, np.ndarray)
    assert X_train.shape[0] == len(sample_payments_df)
    assert X_train.shape[1] == len(pipeline.get_feature_names())
    assert not np.isnan(X_train).any()


def test_fit_on_train_only_no_leakage(sample_payments_df):
    """Verifies pipeline statistics are strictly computed on the training set."""
    train_df, val_df, test_df = chronological_split(sample_payments_df)
    pipeline = PaymentsFeaturePipeline()
    pipeline.fit(train_df)

    # Train mean should match train_df amount mean
    expected_train_mean = float(train_df["amount"].mean())
    assert np.isclose(pipeline.global_mean, expected_train_mean)

    # Transforming val_df and test_df should work cleanly without altering fitted stats
    X_val = pipeline.transform(val_df)
    X_test = pipeline.transform(test_df)

    assert X_val.shape[0] == len(val_df)
    assert X_test.shape[0] == len(test_df)
    assert np.isclose(pipeline.global_mean, expected_train_mean)


def test_unseen_categories_and_accounts(sample_payments_df):
    """Verifies that new unseen accounts and categories in test sets do not cause errors."""
    pipeline = PaymentsFeaturePipeline()
    pipeline.fit(sample_payments_df)

    unseen_df = pd.DataFrame({
        "payment_id": ["PAY_NEW"],
        "account_number": ["ACC_UNKNOWN_999"],  # Unseen account
        "payment_date": ["2024-05-01"],
        "payment_method": ["unseen_rail"],      # Unseen payment method
        "amount": [9999.0],
        "currency": ["JPY"],                    # Unseen currency
        "payment_status": ["completed"]
    })

    X_unseen = pipeline.transform(unseen_df)
    assert X_unseen.shape[0] == 1
    assert not np.isnan(X_unseen).any()