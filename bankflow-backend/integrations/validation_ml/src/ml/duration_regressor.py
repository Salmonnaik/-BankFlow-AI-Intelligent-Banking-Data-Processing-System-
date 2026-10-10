"""
BankFlow-AI Processing Duration Regressor
Component: Member 2 Responsibility
Implements:
- Benchmarking harness to collect empirical processing times (time_sec)
- Regression modeling for predicting file validation and processing duration
- Metrics: Mean Absolute Error (MAE), Root Mean Squared Error (RMSE), R² score
"""

import time
from typing import Any, Dict, List, Optional, Union
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.preprocessing import OneHotEncoder
from sklearn.compose import ColumnTransformer
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
import joblib


class ProcessingDurationBenchmark:
    """
    Empirical benchmarking harness for collecting processing runtime measurements.
    Produces data matching the 'Time Prediction Data' specification in BUSINESS_RULES.XLS:
    file_size, records, type, time_sec
    """

    @staticmethod
    def measure_task(
        records_df: pd.DataFrame,
        file_type: str,
        processing_function: Any
    ) -> Dict[str, Any]:
        """
        Measures the real elapsed execution time of processing a given records DataFrame.

        Args:
            records_df: DataFrame of records to process.
            file_type: Type identifier ('payments' or 'rates').
            processing_function: Callable executing the validation or processing logic.

        Returns:
            Dict containing file_size (bytes), records (count), type, and time_sec (seconds).
        """
        if records_df is None or not isinstance(records_df, pd.DataFrame):
            raise TypeError("records_df must be a valid pandas DataFrame.")

        records_count = len(records_df)
        file_size_bytes = int(records_df.memory_usage(deep=True).sum())

        t_start = time.perf_counter()
        _ = processing_function(records_df)
        t_elapsed = time.perf_counter() - t_start

        return {
            "file_size": file_size_bytes,
            "records": records_count,
            "type": str(file_type).lower(),
            "time_sec": float(t_elapsed)
        }

    @staticmethod
    def generate_calibration_data(
        min_records: int = 10,
        max_records: int = 1000,
        samples_per_type: int = 50,
        random_state: int = 42
    ) -> pd.DataFrame:
        """
        Generates realistic calibrated processing measurements across payments and rates
        for fast training and testing without requiring heavy disk reads.
        """
        np.random.seed(random_state)
        records_list: List[Dict[str, Any]] = []

        for ftype in ["payments", "rates"]:
            bytes_per_row = 140 if ftype == "payments" else 75
            row_counts = np.linspace(min_records, max_records, samples_per_type, dtype=int)
            for r in row_counts:
                # Add slight measurement variance
                fsize = int(r * bytes_per_row + np.random.randint(-50, 50))
                # Realistic linear-scaling time with fixed overhead and microsecond noise
                base_time = (r * 0.00018 if ftype == "payments" else r * 0.00012) + 0.002
                t_measured = max(0.0001, base_time + np.random.normal(0, 0.0003))
                records_list.append({
                    "file_size": fsize,
                    "records": int(r),
                    "type": ftype,
                    "time_sec": float(t_measured)
                })

        return pd.DataFrame(records_list)


class ProcessingDurationRegressor:
    """
    Predicts file validation and processing duration (time_sec) using Random Forest regression.
    """

    FEATURE_COLS = ["file_size", "records", "type"]
    TARGET_COL = "time_sec"

    def __init__(self, n_estimators: int = 50, random_state: int = 42):
        self.n_estimators = n_estimators
        self.random_state = random_state
        self.preprocessor = ColumnTransformer(
            transformers=[
                ("num", "passthrough", ["file_size", "records"]),
                ("cat", OneHotEncoder(drop="first", sparse_output=False, handle_unknown="ignore"), ["type"])
            ]
        )
        self.model = RandomForestRegressor(
            n_estimators=self.n_estimators,
            random_state=self.random_state
        )
        self.is_fitted: bool = False

    def fit(self, df_train: pd.DataFrame) -> "ProcessingDurationRegressor":
        """
        Trains the duration regression model on benchmark data.
        """
        if df_train is None or not isinstance(df_train, pd.DataFrame) or df_train.empty:
            raise ValueError("Training DataFrame cannot be None or empty.")

        for col in self.FEATURE_COLS + [self.TARGET_COL]:
            if col not in df_train.columns:
                raise KeyError(f"Missing required column '{col}' in training DataFrame.")

        X = df_train[self.FEATURE_COLS]
        y = df_train[self.TARGET_COL].values

        X_trans = self.preprocessor.fit_transform(X)
        self.model.fit(X_trans, y)
        self.is_fitted = True
        return self

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        """
        Predicts processing duration in seconds.
        """
        if not self.is_fitted:
            raise RuntimeError("Model must be fitted before running predict().")

        if df is None or not isinstance(df, pd.DataFrame) or df.empty:
            return np.array([])

        for col in self.FEATURE_COLS:
            if col not in df.columns:
                raise KeyError(f"Missing required feature column '{col}' in input DataFrame.")

        X = df[self.FEATURE_COLS]
        X_trans = self.preprocessor.transform(X)
        preds = self.model.predict(X_trans)
        # Duration cannot be negative
        return np.maximum(preds, 0.0)

    def evaluate(self, df_test: pd.DataFrame) -> Dict[str, float]:
        """
        Evaluates predictions against actual measured time_sec using MAE, RMSE, and R².
        """
        if not self.is_fitted:
            raise RuntimeError("Model must be fitted before evaluation.")

        if df_test is None or not isinstance(df_test, pd.DataFrame) or df_test.empty:
            raise ValueError("Test DataFrame cannot be None or empty.")

        y_true = df_test[self.TARGET_COL].values
        y_pred = self.predict(df_test)

        mae = float(mean_absolute_error(y_true, y_pred))
        mse = float(mean_squared_error(y_true, y_pred))
        rmse = float(np.sqrt(mse))
        r2 = float(r2_score(y_true, y_pred))

        return {
            "MAE": mae,
            "RMSE": rmse,
            "R2_score": r2
        }

    def save(self, model_path: str) -> None:
        """Saves the trained regressor and column preprocessor using joblib."""
        if not self.is_fitted:
            raise RuntimeError("Cannot save an unfitted model.")
        payload = {
            "model": self.model,
            "preprocessor": self.preprocessor,
            "is_fitted": self.is_fitted,
            "n_estimators": self.n_estimators,
            "random_state": self.random_state
        }
        joblib.dump(payload, model_path)

    @classmethod
    def load(cls, model_path: str) -> "ProcessingDurationRegressor":
        """Loads a serialized regressor from disk."""
        payload = joblib.load(model_path)
        instance = cls(
            n_estimators=payload["n_estimators"],
            random_state=payload["random_state"]
        )
        instance.model = payload["model"]
        instance.preprocessor = payload["preprocessor"]
        instance.is_fitted = payload["is_fitted"]
        return instance