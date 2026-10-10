"""
BankFlow-AI Unified Processing Pipeline
Component: Member 2 Responsibility
Coordinates end-to-end execution for banking file processing:
1. Ingestion & metadata extraction (file size, record count, timestamps).
2. Processing duration estimation via ML regressor (if available).
3. Core structural validation (PaymentsValidator / RatesValidator).
4. Rule-based anomaly detection (PaymentsAnomalyDetector / RatesAnomalyDetector).
5. Unsupervised ML outlier detection via Isolation Forest (if available).
6. High-resolution execution benchmarking and structured result delivery.
"""

from dataclasses import dataclass, asdict
from datetime import datetime, date
import io
from pathlib import Path
import time
from typing import Any, Dict, List, Literal, Optional, Set, Tuple, Union
import pandas as pd

from src.validation.rates_validator import ValidationError, ValidationBatchResult, RatesValidator

# PaymentsValidator import with graceful fallback
try:
    from src.validation.payments_validator import PaymentsValidator
except ImportError:
    PaymentsValidator = None

from src.anomaly_detection.payments_anomaly_detector import PaymentsAnomalyDetector
from src.anomaly_detection.rates_anomaly_detector import RatesAnomalyDetector
from src.ml.model_loader import (
    ModelLoadResult,
    load_payments_isolation_forest,
    load_duration_regressor
)


@dataclass
class PipelineDependencies:
    """External reference tables and master lookup dependencies."""
    bank_txns_lookup: Optional[Set[Tuple[str, str, float]]] = None
    historical_averages: Optional[Dict[str, float]] = None
    verified_beneficiaries: Optional[Dict[str, Set[str]]] = None
    previous_day_rates: Optional[Dict[Tuple[str, str], float]] = None
    commonly_traded_pairs: Optional[Set[str]] = None
    historical_spread_stats: Optional[Dict[str, Tuple[float, float]]] = None


@dataclass
class PipelineExecutionResult:
    """Structured report returned for backend consumption and monitoring dashboard."""
    file_metadata: Dict[str, Any]
    timing_metrics: Dict[str, Any]
    validation_summary: Dict[str, Any]
    rule_anomaly_summary: Dict[str, Any]
    ml_anomaly_summary: Dict[str, Any]
    data_payload: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        """Converts result to a clean dictionary serializable to JSON."""
        return asdict(self)


class UnifiedPipeline:
    """
    Unified coordinator that runs Validation, Rule Anomalies, ML Outlier Scoring,
    and Runtime Timing in a single fail-safe execution.
    """

    def __init__(
        self,
        reference_date: Optional[date] = None,
        models_dir: Optional[Union[str, Path]] = None,
        enable_ml: bool = True
    ):
        self.reference_date = reference_date if reference_date is not None else date.today()
        self.models_dir = Path(models_dir) if models_dir else None
        self.enable_ml = enable_ml

        # Load models safely via model_loader (cwd-independent, no crash if missing)
        if self.enable_ml:
            iso_path = (self.models_dir / "payments_isolation_forest.joblib") if self.models_dir else None
            dur_path = (self.models_dir / "duration_regressor.joblib") if self.models_dir else None
            self.iso_loader_result: ModelLoadResult = load_payments_isolation_forest(iso_path)
            self.dur_loader_result: ModelLoadResult = load_duration_regressor(dur_path)
        else:
            self.iso_loader_result = ModelLoadResult(None, False, "ML disabled by configuration", Path("."))
            self.dur_loader_result = ModelLoadResult(None, False, "ML disabled by configuration", Path("."))

    def _normalize_input(
        self,
        source: Union[str, Path, io.IOBase, pd.DataFrame]
    ) -> Tuple[pd.DataFrame, str, int]:
        """
        Normalizes various input delivery forms (Path, buffer, DataFrame) into a DataFrame and metadata.
        """
        if isinstance(source, pd.DataFrame):
            df = source.copy()
            file_name = "in_memory_dataframe"
            file_size_bytes = int(df.memory_usage(deep=True).sum()) if not df.empty else 0
            return df, file_name, file_size_bytes

        if isinstance(source, (str, Path)):
            p = Path(source)
            file_name = p.name
            if not p.exists():
                raise FileNotFoundError(f"Source file not found: {p}")
            file_size_bytes = p.stat().st_size
            df = pd.read_csv(p)
            return df, file_name, file_size_bytes

        if hasattr(source, "read"):
            file_name = getattr(source, "name", "uploaded_file.csv")
            content = source.read()
            if isinstance(content, bytes):
                file_size_bytes = len(content)
                df = pd.read_csv(io.BytesIO(content))
            else:
                file_size_bytes = len(content.encode("utf-8"))
                df = pd.read_csv(io.StringIO(content))
            return df, file_name, file_size_bytes

        raise TypeError(f"Unsupported source type: {type(source)}")

    def process(
        self,
        source: Union[str, Path, io.IOBase, pd.DataFrame],
        file_type: Literal["payments", "rates"],
        dependencies: Optional[PipelineDependencies] = None
    ) -> PipelineExecutionResult:
        """
        Executes the full pipeline on payments or rates data.
        """
        deps = dependencies or PipelineDependencies()
        file_type_clean = str(file_type).strip().lower()
        if file_type_clean not in ("payments", "rates"):
            raise ValueError(f"Invalid file_type: '{file_type}'. Must be 'payments' or 'rates'.")

        processed_at = datetime.now().isoformat()
        t_start = time.perf_counter()

        # Step 1: Normalize input
        df, file_name, file_size_bytes = self._normalize_input(source)
        total_records = len(df)

        # Step 2: Predicted Duration Hook
        predicted_duration_sec: Optional[float] = None
        duration_model_status = "unavailable"
        if self.dur_loader_result.is_available and self.dur_loader_result.model is not None:
            try:
                pred_input = pd.DataFrame([{
                    "file_size": file_size_bytes,
                    "records": total_records,
                    "type": file_type_clean
                }])
                preds = self.dur_loader_result.model.predict(pred_input)
                predicted_duration_sec = float(preds[0]) if len(preds) > 0 else None
                duration_model_status = "available"
            except Exception:
                predicted_duration_sec = None
                duration_model_status = "error_during_prediction"
        elif not self.enable_ml:
            duration_model_status = "disabled"

        # Step 3: Core Structural Validation
        if file_type_clean == "payments":
            if PaymentsValidator is None:
                raise ImportError("PaymentsValidator could not be imported from src.validation.payments_validator")
            val_instance = PaymentsValidator()
        else:
            val_instance = RatesValidator(reference_date=self.reference_date)

        val_result: ValidationBatchResult = val_instance.validate_batch(df)

        # Step 4: Rule-Based Anomaly Detection
        if file_type_clean == "payments":
            det_instance = PaymentsAnomalyDetector(
                reference_date=self.reference_date,
                bank_txns_lookup=deps.bank_txns_lookup,
                historical_averages=deps.historical_averages,
                verified_beneficiaries=deps.verified_beneficiaries
            )
        else:
            det_instance = RatesAnomalyDetector(
                reference_date=self.reference_date,
                previous_day_rates=deps.previous_day_rates,
                commonly_traded_pairs=deps.commonly_traded_pairs,
                historical_spread_stats=deps.historical_spread_stats
            )

        ano_result: ValidationBatchResult = det_instance.detect_anomalies(df)

        # Step 5: Machine Learning Outlier Scoring (Payments Isolation Forest)
        ml_summary: Dict[str, Any] = {
            "model_status": "unavailable",
            "model_type": "None",
            "outliers_flagged": 0,
            "outlier_percentage": 0.0,
            "outlier_records": [],
            "disclaimer": "Scores indicate statistical deviation from baseline distributions, not confirmed fraud."
        }

        if file_type_clean == "payments" and self.enable_ml:
            if self.iso_loader_result.is_available and self.iso_loader_result.model is not None:
                ml_summary["model_status"] = "available"
                ml_summary["model_type"] = "Isolation Forest (Unsupervised)"
                if not df.empty:
                    try:
                        scores = self.iso_loader_result.model.score(df)
                        outliers = [s for s in scores if s.is_anomaly]
                        ml_summary["outliers_flagged"] = len(outliers)
                        ml_summary["outlier_percentage"] = round((len(outliers) / total_records) * 100.0, 2)
                        ml_summary["outlier_records"] = [
                            {
                                "row_index": o.row_index,
                                "record_id": o.record_id,
                                "anomaly_score": round(o.anomaly_score, 4),
                                "is_statistical_outlier": o.is_anomaly,
                                "decision_score": round(o.decision_score, 4)
                            }
                            for o in outliers
                        ]
                    except Exception as ex:
                        ml_summary["model_status"] = f"error: {ex}"
            else:
                ml_summary["model_status"] = "unavailable"
        elif file_type_clean == "rates":
            ml_summary["model_status"] = "not_applicable"
            ml_summary["model_type"] = "N/A (Rates uses rule & statistical spread detection)"
        elif not self.enable_ml:
            ml_summary["model_status"] = "disabled"

        # Step 6: Actual Execution Timing & Result Assembly
        actual_duration_sec = float(time.perf_counter() - t_start)

        file_metadata = {
            "file_name": file_name,
            "file_type": file_type_clean,
            "file_size_bytes": file_size_bytes,
            "total_records": total_records,
            "processed_at": processed_at
        }

        timing_metrics = {
            "predicted_duration_sec": round(predicted_duration_sec, 4) if predicted_duration_sec is not None else None,
            "actual_duration_sec": round(actual_duration_sec, 4),
            "duration_model_status": duration_model_status
        }

        validation_summary = {
            "is_valid": val_result.is_valid,
            "valid_records_count": val_result.valid_records_count,
            "invalid_records_count": val_result.invalid_records_count,
            "errors": [
                {
                    "row_index": e.row_index,
                    "field_name": e.field_name,
                    "error_code": e.error_code,
                    "message": e.message,
                    "value": str(e.value) if e.value is not None else None
                }
                for e in val_result.errors
            ]
        }

        rule_anomaly_summary = {
            "total_anomalies_flagged": len(ano_result.warnings),
            "warnings": [
                {
                    "row_index": w.row_index,
                    "field_name": w.field_name,
                    "error_code": w.error_code,
                    "message": w.message,
                    "value": str(w.value) if w.value is not None else None
                }
                for w in ano_result.warnings
            ],
            "unavailable_checks": getattr(det_instance, "unavailable_checks", [])
        }

        data_payload = {
            "valid_rows": val_result.valid_rows,
            "invalid_rows": val_result.invalid_rows
        }

        return PipelineExecutionResult(
            file_metadata=file_metadata,
            timing_metrics=timing_metrics,
            validation_summary=validation_summary,
            rule_anomaly_summary=rule_anomaly_summary,
            ml_anomaly_summary=ml_summary,
            data_payload=data_payload
        )