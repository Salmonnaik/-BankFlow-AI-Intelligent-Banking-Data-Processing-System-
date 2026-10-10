"""
BankFlow-AI Feature Engineering & Data Splitting
Component: Member 2 Responsibility
Implements:
- Leakage-free chronological dataset splitting (70% Train, 15% Validation, 15% Test)
- Fit-on-train-only feature engineering pipeline for payment transaction records
"""

from datetime import datetime
from typing import Dict, List, Optional, Tuple, Union
import numpy as np
import pandas as pd
from sklearn.preprocessing import StandardScaler, OneHotEncoder


def chronological_split(
    df: pd.DataFrame,
    date_column: str = "payment_date",
    train_ratio: float = 0.70,
    val_ratio: float = 0.15,
    test_ratio: float = 0.15
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    Splits a DataFrame chronologically into Train (70%), Validation (15%), and Test (15%) sets.
    Prevents temporal data leakage by strictly sorting by date before slicing.

    Args:
        df: Input DataFrame.
        date_column: Name of the date column to sort by.
        train_ratio: Proportion of training data (default 0.70).
        val_ratio: Proportion of validation data (default 0.15).
        test_ratio: Proportion of test data (default 0.15).

    Returns:
        Tuple of (train_df, val_df, test_df) as independent DataFrames.
    """
    if df is None or not isinstance(df, pd.DataFrame):
        raise TypeError("Input 'df' must be a valid pandas DataFrame.")

    if df.empty:
        raise ValueError("Cannot split an empty DataFrame.")

    if date_column not in df.columns:
        raise KeyError(f"Date column '{date_column}' not found in DataFrame.")

    if not np.isclose(train_ratio + val_ratio + test_ratio, 1.0, atol=1e-4):
        raise ValueError("train_ratio, val_ratio, and test_ratio must sum to 1.0.")

    # Parse dates safely and sort chronologically
    df_sorted = df.copy()
    try:
        df_sorted["_parsed_dt"] = pd.to_datetime(df_sorted[date_column])
    except Exception as e:
        raise ValueError(f"Failed to parse dates in column '{date_column}': {e}")

    df_sorted = df_sorted.sort_values(by="_parsed_dt", kind="mergesort").reset_index(drop=True)
    df_sorted = df_sorted.drop(columns=["_parsed_dt"])

    n = len(df_sorted)
    if n < 3:
        n_train = max(1, int(n * train_ratio))
        train_df = df_sorted.iloc[:n_train].copy().reset_index(drop=True)
        val_df = df_sorted.iloc[n_train:n_train+1].copy().reset_index(drop=True)
        test_df = df_sorted.iloc[n_train+1:].copy().reset_index(drop=True)
        return train_df, val_df, test_df

    n_train = int(n * train_ratio)
    n_val = int(n * val_ratio)

    train_df = df_sorted.iloc[:n_train].copy().reset_index(drop=True)
    val_df = df_sorted.iloc[n_train:n_train + n_val].copy().reset_index(drop=True)
    test_df = df_sorted.iloc[n_train + n_val:].copy().reset_index(drop=True)

    return train_df, val_df, test_df


class PaymentsFeaturePipeline:
    """
    Feature transformation pipeline for Payments dataset.
    Follows strict fit-on-train-only conventions to avoid statistical leakage.
    """

    CATEGORICAL_COLUMNS = ["payment_method", "currency", "payment_status"]

    def __init__(self):
        self.scaler = StandardScaler()
        self.encoder = OneHotEncoder(handle_unknown="ignore", sparse_output=False)
        self.account_stats: Dict[str, Tuple[float, float]] = {}
        self.global_mean: float = 0.0
        self.global_std: float = 1.0
        self.is_fitted: bool = False
        self.feature_names_: List[str] = []

    def _extract_date_features(self, s_date: pd.Series) -> pd.DataFrame:
        """Extracts calendar features from date strings/timestamps."""
        dt = pd.to_datetime(s_date, errors="coerce")
        day_of_week = dt.dt.dayofweek.fillna(0).astype(float)
        day_of_month = dt.dt.day.fillna(1).astype(float)
        is_weekend = (day_of_week >= 5).astype(float)
        return pd.DataFrame({
            "day_of_week": day_of_week,
            "day_of_month": day_of_month,
            "is_weekend": is_weekend
        })

    def fit(self, df: pd.DataFrame) -> "PaymentsFeaturePipeline":
        """
        Fits scalers, encoders, and account baselines strictly on the training DataFrame.
        """
        if df is None or not isinstance(df, pd.DataFrame) or df.empty:
            raise ValueError("Training DataFrame cannot be None or empty.")

        # 1. Compute global and per-account amount baselines on train set only
        amounts = pd.to_numeric(df.get("amount", pd.Series(dtype=float)), errors="coerce").fillna(0.0)
        self.global_mean = float(amounts.mean())
        self.global_std = float(amounts.std()) if len(amounts) > 1 and amounts.std() > 0 else 1.0

        if "account_number" in df.columns:
            df_acc = pd.DataFrame({"account": df["account_number"].astype(str), "amount": amounts})
            grouped = df_acc.groupby("account")["amount"].agg(["mean", "std"])
            for acc, row in grouped.iterrows():
                mean_val = float(row["mean"])
                std_val = float(row["std"]) if pd.notna(row["std"]) and row["std"] > 0 else self.global_std
                self.account_stats[str(acc)] = (mean_val, std_val)

        # 2. Extract numeric features
        log_amount = np.log1p(np.maximum(amounts.values, 0.0))
        zscores = []
        accounts = df.get("account_number", pd.Series(dtype=str)).astype(str).values
        for acc, amt in zip(accounts, amounts.values):
            if acc in self.account_stats:
                m, s = self.account_stats[acc]
                zscores.append((amt - m) / (s + 1e-6))
            else:
                zscores.append((amt - self.global_mean) / (self.global_std + 1e-6))
        zscores = np.array(zscores)

        # 3. Extract date features
        date_feats = self._extract_date_features(df.get("payment_date", pd.Series(dtype=str)))

        num_matrix = np.column_stack([
            amounts.values,
            log_amount,
            zscores,
            date_feats["day_of_week"].values,
            date_feats["day_of_month"].values,
            date_feats["is_weekend"].values
        ])
        self.scaler.fit(num_matrix)

        # 4. Fit categorical one-hot encoder
        cat_df = pd.DataFrame()
        for col in self.CATEGORICAL_COLUMNS:
            if col in df.columns:
                cat_df[col] = df[col].astype(str).fillna("missing")
            else:
                cat_df[col] = "missing"
        self.encoder.fit(cat_df)

        # 5. Store feature names
        num_names = ["amount", "log_amount", "amount_zscore_per_account", "day_of_week", "day_of_month", "is_weekend"]
        cat_names = list(self.encoder.get_feature_names_out(self.CATEGORICAL_COLUMNS))
        self.feature_names_ = num_names + cat_names
        self.is_fitted = True
        return self

    def transform(self, df: pd.DataFrame) -> np.ndarray:
        """
        Transforms any partition (Train, Val, Test) using the fitted statistics.
        Handles unseen accounts or categories gracefully without errors or leakage.
        """
        if not self.is_fitted:
            raise RuntimeError("Pipeline must be fitted before calling transform().")

        if df is None or not isinstance(df, pd.DataFrame) or df.empty:
            return np.empty((0, len(self.feature_names_)))

        amounts = pd.to_numeric(df.get("amount", pd.Series(dtype=float)), errors="coerce").fillna(0.0)
        log_amount = np.log1p(np.maximum(amounts.values, 0.0))

        # Calculate z-score using train stats
        zscores = []
        accounts = df.get("account_number", pd.Series(dtype=str)).astype(str).values
        for acc, amt in zip(accounts, amounts.values):
            if acc in self.account_stats:
                m, s = self.account_stats[acc]
                zscores.append((amt - m) / (s + 1e-6))
            else:
                zscores.append((amt - self.global_mean) / (self.global_std + 1e-6))
        zscores = np.array(zscores)

        date_feats = self._extract_date_features(df.get("payment_date", pd.Series(dtype=str)))

        num_matrix = np.column_stack([
            amounts.values,
            log_amount,
            zscores,
            date_feats["day_of_week"].values,
            date_feats["day_of_month"].values,
            date_feats["is_weekend"].values
        ])
        num_scaled = self.scaler.transform(num_matrix)

        cat_df = pd.DataFrame()
        for col in self.CATEGORICAL_COLUMNS:
            if col in df.columns:
                cat_df[col] = df[col].astype(str).fillna("missing")
            else:
                cat_df[col] = "missing"
        cat_encoded = self.encoder.transform(cat_df)

        return np.hstack([num_scaled, cat_encoded])

    def fit_transform(self, df: pd.DataFrame) -> np.ndarray:
        """Fits on training data and returns transformed feature matrix."""
        return self.fit(df).transform(df)

    def get_feature_names(self) -> List[str]:
        """Returns the list of transformed feature column names."""
        return list(self.feature_names_)