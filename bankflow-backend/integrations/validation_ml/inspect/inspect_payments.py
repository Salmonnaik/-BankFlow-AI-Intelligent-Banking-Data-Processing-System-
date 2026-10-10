import sys
from pathlib import Path
from datetime import datetime
import pandas as pd

# Add the project root to sys.path so 'src' can be imported
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.validation.payments_validator import PaymentsValidator

# Record loading timestamp
load_timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

# Path to the dataset
data_file = PROJECT_ROOT / "data" / "payments_sample_100.csv"
df = pd.read_csv(data_file)

# Run validation
validator = PaymentsValidator()
res = validator.validate_batch(df)

# Print Summary
print("=" * 60)
print(f"File Loaded At         : {load_timestamp}")
print(f"Total Payments Checked : {res.total_records}")
print(f"Valid Payments         : {res.valid_records_count}")
print(f"Invalid Payments       : {res.invalid_records_count}")
print("=" * 60)

# Print Short, Simple Reasons
if res.errors:
    print("\nPayments with Issues:\n")
    for err in res.errors:
        row = df.iloc[err.row_index]
        pid = row.get("payment_id")

        # Simple short message translation
        short_reason = err.message
        if err.error_code == "MALFORMED_IFSC_CODE":
            short_reason = f"IFSC code '{err.value}' is invalid (must be exactly 11 characters)."
        elif err.error_code == "MISSING_IFSC_FOR_BANK_TRANSFER":
            short_reason = "Missing IFSC code for a bank transfer."
        elif err.error_code == "INVALID_AMOUNT_NON_POSITIVE":
            short_reason = "Payment amount must be greater than zero."
        elif err.error_code == "UNSUPPORTED_CURRENCY":
            short_reason = f"Currency '{err.value}' is not supported."
        elif err.error_code == "INVALID_PAYMENT_METHOD":
            short_reason = f"Payment method '{err.value}' is not allowed."

        print(f"• Row {err.row_index + 1} (Payment ID: {pid})")
        print(f"  Problem: {short_reason}\n")
else:
    print("\nAll payments look good! No errors found.")