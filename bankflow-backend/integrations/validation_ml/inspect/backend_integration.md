BankFlow-AI: Member 2 Component Integration Guide

This guide describes how the backend pipeline should integrate and invoke Member 2's components:
1. Structural Validation (`PaymentsValidator`, `RatesValidator`)
2. Rule-Based Anomaly Detection (`PaymentsAnomalyDetector`, `RatesAnomalyDetector`)
3. Machine Learning Outlier Detection (`PaymentsIsolationForest`)
4. Processing Duration Estimation (`ProcessingDurationRegressor`)

---

## 1. Pipeline Execution Flow

For any incoming file batch, execution should follow this sequence:

Incoming CSV File
│
▼
[1. Structural Validation] ─── (Fatal errors reject invalid rows)
│
▼ (Valid rows passed forward)
[2. Rule-Based Anomaly Detector] ─── (Flags non-fatal business warnings)
│
▼
[3. ML Outlier Scoring] ─── (Calculates statistical anomaly scores)
│
▼
[4. Duration Prediction] ─── (Estimates task runtimes for queuing)


---

## 2. Component Usage & Code Examples

### A. Structural Validation

```python
import pandas as pd
from src.validation.payments_validator import PaymentsValidator
from src.validation.rates_validator import RatesValidator

df = pd.read_csv("data/payments_sample_100.csv")

# Initialize and validate
validator = PaymentsValidator()
result = validator.validate_batch(df)

if not result.is_valid:
    print(f"Fatal validation rejections: {result.invalid_records_count}")
    for err in result.errors:
        print(f"Row {err.row_index}: {err.error_code} - {err.message}")

# Valid rows for downstream processing
valid_records = result.valid_rows
B. Rule-Based Anomaly Detection
Python
from datetime import date
from src.anomaly_detection.payments_anomaly_detector import PaymentsAnomalyDetector

# Lookups supplied via dependency injection (or None if unavailable)
detector = PaymentsAnomalyDetector(
    reference_date=date.today(),
    bank_txns_lookup=None,          # Set of (account_number, date_str, amount)
    historical_averages=None,       # Dict of account_number -> average amount
    verified_beneficiaries=None     # Dict of account_number -> set of IFSC codes
)

anomaly_result = detector.detect_anomalies(df)
for warning in anomaly_result.warnings:
    print(f"Row {warning.row_index}: {warning.error_code} - {warning.message}")
Note: All anomaly warnings have is_warning=True and do not halt file processing.

C. Machine Learning Outlier Detection (Isolation Forest)
Python
from src.ml.payments_isolation_forest import PaymentsIsolationForest

# Load pre-trained model artifact
model = PaymentsIsolationForest.load("models/payments_isolation_forest.joblib")

# Score incoming records
scores = model.score(df)

for res in scores:
    if res.is_anomaly:
        print(f"Record {res.record_id}: Statistical outlier (Score: {res.anomaly_score:.4f})")
Note: Anomaly scores represent statistical deviation from baseline distributions. They do not constitute proof of fraudulent intent.

D. Processing Duration Estimation
Python
import pandas as pd
from src.ml.duration_regressor import ProcessingDurationRegressor

# Load pre-trained regressor artifact
regressor = ProcessingDurationRegressor.load("models/duration_regressor.joblib")

# Predict duration for scheduler/queue management
batch_info = pd.DataFrame([{
    "file_size": 14000,       # Size in bytes
    "records": 100,           # Number of rows
    "type": "payments"        # "payments" or "rates"
}])

predicted_seconds = regressor.predict(batch_info)[0]
print(f"Estimated processing duration: {predicted_seconds:.4f}s")
3. Data Schema Contracts
Validation Return Object: ValidationBatchResult
total_records: int

valid_records_count: int

invalid_records_count: int

errors: List[ValidationError] (Fatal validation failures)

warnings: List[ValidationError] (Non-fatal business anomalies, is_warning=True)

valid_rows: List[Dict[str, Any]]

invalid_rows: List[Dict[str, Any]]

ML Return Object: MLAnomalyResult
row_index: int

record_id: str

anomaly_score: float (Higher value indicates greater statistical divergence)

is_anomaly: bool (True if flagged by contamination threshold)

decision_score: float (Raw decision function value)


5. Press `Ctrl + S` to save the file.

---

### Step 2: Verify the Generated Models

Run this command in your PowerShell terminal to confirm both model binaries exist in your `models/` directory:

```powershell
Get-ChildItem models/