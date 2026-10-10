"""
BankFlow-AI Unsupervised Payments Outlier Detection
Component: Member 2 Responsibility
Implements Isolation Forest anomaly detection for payment transactions:
- Statistical outlier scoring (amount spikes, unusual feature combinations)
- Continuous anomaly score output and binary outlier classification
- Model evaluation (distribution analysis, empirical outlier rates)
- Model serialization via joblib
"""

from dataclasses import dataclass, asdict
from typing import Any, Dict, List, Optional, Union
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
import joblib

from src.ml.feature_engineering import PaymentsFeaturePipeline


@dataclass
class MLAnomalyResult:
    """Encapsulates the ML anomaly scoring output for a single record."""
    row_index: int
    record_id: str
    anomaly_score: float  # Higher score indicates higher likelihood of being an outlier
    is_anomaly: bool      # True if flagged as a statistical outlier by model threshold
    decision_score: float # Raw scikit-learn decision function score


class PaymentsIsolationForest:
    """
    Unsupervised Isolation Forest anomaly detector for payment records.
    Scores transactions independently from rule-based validation checks.
    """

    def __init__(
        self,
        contamination: float = 0.03,
        n_estimators: int = 100,
        random_state: int = 42,
        pipeline: Optional[PaymentsFeaturePipeline] = None
    ):
        """
        Args:
            contamination: Expected proportion of outliers in the dataset (default 3%).
            n_estimators: Number of isolation trees (default 100).
            random_state: Seed for reproducible isolation tree partitions.
            pipeline: Optional pre-configured feature pipeline.
        """
        self.contamination = contamination
        self.n_estimators = n_estimators
        self.random_state = random_state
        self.pipeline = pipeline or PaymentsFeaturePipeline()
        self.model = IsolationForest(
            contamination=self.contamination,
            n_estimators=self.n_estimators,
            random_state=self.random_state
        )
        self.is_fitted: bool = False

    def fit(self, df_train: pd.DataFrame) -> "PaymentsIsolationForest":
        """
        Fits the feature pipeline and Isolation Forest model on the training set.
        """
        if df_train is None or not isinstance(df_train, pd.DataFrame) or df_train.empty:
            raise ValueError("Training DataFrame cannot be None or empty.")

        X_train = self.pipeline.fit_transform(df_train)
        self.model.fit(X_train)
        self.is_fitted = True
        return self

    def score(self, df: pd.DataFrame) -> List[MLAnomalyResult]:
        """
        Computes continuous decision scores and identifies statistical outliers.

        Returns:
            List of MLAnomalyResult dataclass instances for each row.
        """
        if not self.is_fitted:
            raise RuntimeError("Model must be fitted before running score().")

        if df is None or not isinstance(df, pd.DataFrame) or df.empty:
            return []

        X = self.pipeline.transform(df)
        raw_decision_scores = self.model.decision_function(X)
        preds = self.model.predict(X)

        # In scikit-learn:
        # decision_function: lower/negative = more anomalous.
        # anomaly_score: invert so higher values indicate greater anomaly likelihood.
        anomaly_scores = -raw_decision_scores

        results: List[MLAnomalyResult] = []
        record_ids = df.get("payment_id", pd.Series([f"row_{i}" for i in range(len(df))])).astype(str).values

        for idx in range(len(df)):
            is_outlier = bool(preds[idx] == -1)
            results.append(MLAnomalyResult(
                row_index=idx,
                record_id=record_ids[idx],
                anomaly_score=float(anomaly_scores[idx]),
                is_anomaly=is_outlier,
                decision_score=float(raw_decision_scores[idx])
            ))

        return results

    def evaluate(
        self,
        df_eval: pd.DataFrame,
        ground_truth_labels: Optional[pd.Series] = None
    ) -> Dict[str, Any]:
        """
        Evaluates model predictions on evaluation data.
        Provides score distribution metrics, and computes precision/recall/F1 if ground truth is supplied.
        """
        if not self.is_fitted:
            raise RuntimeError("Model must be fitted before evaluation.")

        results = self.score(df_eval)
        if not results:
            return {"total_records": 0, "status": "Empty evaluation dataset"}

        anomaly_scores = np.array([r.anomaly_score for r in results])
        is_outliers = np.array([r.is_anomaly for r in results])

        metrics: Dict[str, Any] = {
            "total_records": len(results),
            "outliers_flagged": int(np.sum(is_outliers)),
            "outlier_percentage": float(np.mean(is_outliers) * 100.0),
            "anomaly_score_mean": float(np.mean(anomaly_scores)),
            "anomaly_score_std": float(np.std(anomaly_scores)),
            "anomaly_score_min": float(np.min(anomaly_scores)),
            "anomaly_score_median": float(np.median(anomaly_scores)),
            "anomaly_score_max": float(np.max(anomaly_scores)),
            "anomaly_score_p95": float(np.percentile(anomaly_scores, 95)),
            "supervised_metrics": "Unavailable (unlabeled operational dataset)"
        }

        if ground_truth_labels is not None and len(ground_truth_labels) == len(df_eval):
            y_true = np.array(ground_truth_labels).astype(int)
            y_pred = is_outliers.astype(int)
            tp = int(np.sum((y_true == 1) & (y_pred == 1)))
            fp = int(np.sum((y_true == 0) & (y_pred == 1)))
            fn = int(np.sum((y_true == 1) & (y_pred == 0)))
            precision = float(tp / (tp + fp)) if (tp + fp) > 0 else 0.0
            recall = float(tp / (tp + fn)) if (tp + fn) > 0 else 0.0
            f1 = float(2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0

            metrics["supervised_metrics"] = {
                "precision": precision,
                "recall": recall,
                "f1_score": f1
            }

        return metrics

    def save(self, model_path: str) -> None:
        """Saves the trained model and feature pipeline using joblib."""
        if not self.is_fitted:
            raise RuntimeError("Cannot save an unfitted model.")
        payload = {
            "model": self.model,
            "pipeline": self.pipeline,
            "contamination": self.contamination,
            "n_estimators": self.n_estimators,
            "random_state": self.random_state,
            "is_fitted": self.is_fitted
        }
        joblib.dump(payload, model_path)

    @classmethod
    def load(cls, model_path: str) -> "PaymentsIsolationForest":
        """Loads a serialized model and pipeline from disk."""
        payload = joblib.load(model_path)
        instance = cls(
            contamination=payload["contamination"],
            n_estimators=payload["n_estimators"],
            random_state=payload["random_state"],
            pipeline=payload["pipeline"]
        )
        instance.model = payload["model"]
        instance.is_fitted = payload["is_fitted"]
        return instance