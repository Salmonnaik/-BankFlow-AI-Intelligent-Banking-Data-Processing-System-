"""Anomaly detection and processing-time prediction (scikit-learn).

Honesty rules: when a model cannot be trained (too little data) the result says so (`is_fallback`,
`insufficient_data`) instead of presenting a heuristic as a trained model.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.linear_model import LinearRegression

MIN_ROWS_FOR_ISOLATION_FOREST = 30
MIN_SAMPLES_FOR_DURATION_MODEL = 10


@dataclass
class TxRow:
    row_number: int
    transaction_id: str
    account: str
    amount: Decimal
    timestamp: datetime
    transaction_type: str


@dataclass
class AnomalyResult:
    row_number: int
    transaction_id: str
    anomaly_type: str
    score: float  # 0-1, higher = more unusual
    severity: str
    explanation: str
    recommended_action: str


def _severity(score: float) -> str:
    if score >= 0.8:
        return "critical"
    if score >= 0.65:
        return "high"
    if score >= 0.5:
        return "medium"
    return "low"


def _robust_z(values: np.ndarray) -> np.ndarray:
    median = np.median(values)
    mad = np.median(np.abs(values - median))
    if mad == 0:
        std = values.std()
        return np.zeros_like(values) if std == 0 else (values - median) / std
    return 0.6745 * (values - median) / mad


def detect_anomalies(rows: list[TxRow], contamination: float = 0.03) -> tuple[list[AnomalyResult], str]:
    """Returns (anomalies, method). method is 'isolation_forest', 'robust_zscore' or 'none'."""
    if len(rows) < 5:
        return [], "none"

    amounts = np.array([float(r.amount) for r in rows])
    log_amt = np.log1p(amounts)
    z_amt = _robust_z(log_amt)
    median_amount = float(np.median(amounts))

    flagged: dict[int, tuple[float, str]] = {}  # index -> (score, method note)

    if len(rows) >= MIN_ROWS_FOR_ISOLATION_FOREST:
        types = sorted({r.transaction_type for r in rows})
        type_idx = np.array([types.index(r.transaction_type) for r in rows])
        acct_counts: dict[str, int] = {}
        for r in rows:
            acct_counts[r.account] = acct_counts.get(r.account, 0) + 1
        features = np.column_stack([
            log_amt,
            [r.timestamp.hour for r in rows],
            [r.timestamp.weekday() for r in rows],
            type_idx,
            [acct_counts[r.account] for r in rows],
        ])
        model = IsolationForest(n_estimators=100, contamination=min(max(contamination, 0.005), 0.25), random_state=42)
        model.fit(features)
        labels = model.predict(features)
        raw_scores = -model.score_samples(features)  # roughly 0.3 (normal) .. 0.8 (very anomalous)
        score_z = _robust_z(raw_scores)
        for i, label in enumerate(labels):
            # `contamination` only caps how many rows IF may flag. A row is reported only if it is ALSO a real
            # outlier (extreme amount, or an extreme score within this file), so clean files produce no alerts.
            if label == -1 and (abs(z_amt[i]) >= 3.5 or score_z[i] >= 5.0):
                flagged[i] = (float(np.clip(raw_scores[i], 0.0, 1.0)), "isolation_forest")
        method = "isolation_forest"
    else:
        method = "robust_zscore"
        for i, z in enumerate(z_amt):
            if abs(z) >= 3.5:
                flagged[i] = (float(min(1.0, abs(z) / 10.0)), "robust_zscore")

    # Rule: same account + amount + minute is very likely a duplicate submission
    seen: dict[tuple, int] = {}
    for i, r in enumerate(rows):
        key = (r.account, str(r.amount), r.timestamp.replace(second=0, microsecond=0))
        if key in seen:
            flagged[i] = (max(flagged.get(i, (0.0, ""))[0], 0.7), "rule_duplicate")
        else:
            seen[key] = i

    results: list[AnomalyResult] = []
    for i, (score, source) in sorted(flagged.items()):
        r = rows[i]
        if source == "rule_duplicate":
            results.append(AnomalyResult(
                r.row_number, r.transaction_id, "possible_duplicate", score, _severity(score),
                "Another transaction in this file has the same account, amount and minute.",
                "Confirm with the source system that this is not a duplicate submission.",
            ))
        elif abs(z_amt[i]) >= 3.0 and amounts[i] > median_amount:
            ratio = amounts[i] / median_amount if median_amount else math.inf
            results.append(AnomalyResult(
                r.row_number, r.transaction_id, "unusual_amount", score, _severity(score),
                f"Amount {r.amount} is {ratio:,.1f}x this file's median ({median_amount:,.2f}). Flagged by {source.replace('_', ' ')}.",
                "Verify the amount with the originating branch before approving.",
            ))
        elif r.timestamp.hour < 5:
            results.append(AnomalyResult(
                r.row_number, r.transaction_id, "off_hours_activity", score, _severity(score),
                f"Transaction at {r.timestamp:%H:%M} UTC combined with its amount and account activity is unusual for this file. Flagged by {source.replace('_', ' ')}.",
                "Review for unauthorised or automated activity.",
            ))
        else:
            results.append(AnomalyResult(
                r.row_number, r.transaction_id, "unusual_pattern", score, _severity(score),
                f"The combination of amount, time, type and account activity differs from the rest of this file. Flagged by {source.replace('_', ' ')}.",
                "Review the transaction manually.",
            ))
    return results, method


# ---------------------------------------------------------------- duration prediction
@dataclass
class DurationEstimate:
    seconds: float
    lower: float
    upper: float
    version: str
    is_fallback: bool


def heuristic_duration(size_bytes: int, file_type: str) -> float:
    size_mb = size_bytes / (1024 * 1024)
    return 1.0 + size_mb * 2.0 + (2.0 if file_type == "excel" else 0.0)


def predict_duration(size_bytes: int, file_type: str, history: list[tuple[int, str, float]]) -> DurationEstimate:
    """`history` = [(file_size, file_type, actual_seconds)] of finished files."""
    if len(history) >= MIN_SAMPLES_FOR_DURATION_MODEL:
        X = np.array([[s / (1024 * 1024), 1.0 if t == "excel" else 0.0] for s, t, _ in history])
        y = np.array([d for _, _, d in history])
        model = LinearRegression().fit(X, y)
        resid = y - model.predict(X)
        margin = float(1.96 * resid.std()) if len(history) > 2 else 0.0
        pred = max(float(model.predict([[size_bytes / (1024 * 1024), 1.0 if file_type == "excel" else 0.0]])[0]), 0.1)
        return DurationEstimate(pred, max(pred - margin, 0.0), pred + margin, f"linear-regression-n{len(history)}", False)
    base = heuristic_duration(size_bytes, file_type)
    return DurationEstimate(base, base * 0.5, base * 1.5, "heuristic-v1", True)
