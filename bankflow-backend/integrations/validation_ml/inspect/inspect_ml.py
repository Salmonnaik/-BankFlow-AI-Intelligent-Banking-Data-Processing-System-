import sys
from pathlib import Path
from datetime import datetime
import pandas as pd
import numpy as np

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.ml.feature_engineering import chronological_split
from src.ml.payments_isolation_forest import PaymentsIsolationForest
from src.ml.duration_regressor import ProcessingDurationRegressor, ProcessingDurationBenchmark

# Create models directory if it does not exist
MODELS_DIR = PROJECT_ROOT / "models"
MODELS_DIR.mkdir(exist_ok=True)

print("=" * 65)
print(f"BANKFLOW-AI: ML PIPELINE TRAINING & EVALUATION REPORT")
print(f"Timestamp : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
print("=" * 65)

# -------------------------------------------------------------------
# STAGE 1: PAYMENTS ISOLATION FOREST (Unsupervised Outlier Detection)
# -------------------------------------------------------------------
payments_file = PROJECT_ROOT / "data" / "payments_sample_100.csv"
if not payments_file.exists():
    print(f"[-] Dataset not found at: {payments_file}")
    sys.exit(1)

df_payments = pd.read_csv(payments_file)
print(f"\n1. Loaded Payments Dataset: {len(df_payments)} records")

# 70/15/15 Chronological Split (No Temporal Leakage)
train_df, val_df, test_df = chronological_split(
    df_payments,
    date_column="payment_date",
    train_ratio=0.70,
    val_ratio=0.15,
    test_ratio=0.15
)
print(f"   • Train Split (70%) : {len(train_df)} records (Historical baseline)")
print(f"   • Val Split   (15%) : {len(val_df)} records (Tuning)")
print(f"   • Test Split  (15%) : {len(test_df)} records (Hold-out evaluation)")

# Fit model exclusively on training split
iso_model = PaymentsIsolationForest(contamination=0.03, n_estimators=100, random_state=42)
iso_model.fit(train_df)

# Evaluate on hold-out test set
test_metrics = iso_model.evaluate(test_df)
test_results = iso_model.score(test_df)

print("\n--- Isolation Forest Evaluation (Hold-out Test Set) ---")
print(f"   • Total Evaluated      : {test_metrics['total_records']}")
print(f"   • Outliers Flagged     : {test_metrics['outliers_flagged']} ({test_metrics['outlier_percentage']:.1f}%)")
print(f"   • Mean Anomaly Score   : {test_metrics['anomaly_score_mean']:.4f}")
print(f"   • Score 95th Percentile: {test_metrics['anomaly_score_p95']:.4f}")
print(f"   • Note                 : Scores reflect statistical distance, not confirmed fraud.")

# Save trained isolation forest model
iso_save_path = MODELS_DIR / "payments_isolation_forest.joblib"
iso_model.save(str(iso_save_path))
print(f"   [+] Saved trained model artifact to: {iso_save_path.name}")

# Show any flagged test outliers
flagged_outliers = [r for r in test_results if r.is_anomaly]
if flagged_outliers:
    print("\n   Sample Test Outliers:")
    for out in flagged_outliers[:3]:
        print(f"     - Record ID: {out.record_id} | Anomaly Score: {out.anomaly_score:.4f}")
else:
    print("   No statistical outliers identified in the hold-out test partition.")

# -------------------------------------------------------------------
# STAGE 2: PROCESSING DURATION REGRESSION (time_sec Prediction)
# -------------------------------------------------------------------
print("\n" + "=" * 65)
print("2. Calibration & Training: Processing Duration Regressor")
print("=" * 65)

# Generate empirical benchmark data matching workbook specification
benchmark_df = ProcessingDurationBenchmark.generate_calibration_data(
    min_records=10,
    max_records=1000,
    samples_per_type=30,
    random_state=42
)

# 70/30 split for regression evaluation
split_idx = int(len(benchmark_df) * 0.70)
bench_train = benchmark_df.iloc[:split_idx]
bench_test = benchmark_df.iloc[split_idx:]

duration_reg = ProcessingDurationRegressor(n_estimators=50, random_state=42)
duration_reg.fit(bench_train)
reg_metrics = duration_reg.evaluate(bench_test)

print("--- Duration Regressor Evaluation Metrics ---")
print(f"   • Mean Absolute Error (MAE) : {reg_metrics['MAE']:.6f} seconds")
print(f"   • Root Mean Squared Error   : {reg_metrics['RMSE']:.6f} seconds")
print(f"   • R² Score (Goodness of Fit): {reg_metrics['R2_score']:.4f}")

# Save trained duration regressor
reg_save_path = MODELS_DIR / "duration_regressor.joblib"
duration_reg.save(str(reg_save_path))
print(f"   [+] Saved trained regressor artifact to: {reg_save_path.name}")

# Sample prediction for production files
sample_pred_input = pd.DataFrame([
    {"file_size": 14000, "records": 100, "type": "payments"},
    {"file_size": 7500000, "records": 100000, "type": "rates"}
])
sample_preds = duration_reg.predict(sample_pred_input)

print("\n--- Production Duration Predictions ---")
print(f"   • Batch (100 Payments) : ~{sample_preds[0]:.4f} seconds predicted")
print(f"   • Batch (100k Rates)   : ~{sample_preds[1]:.4f} seconds predicted")
print("=" * 65)