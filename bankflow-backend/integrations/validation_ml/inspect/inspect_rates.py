import sys
from pathlib import Path
from datetime import datetime, date
import pandas as pd

# Add the project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.validation.rates_validator import RatesValidator

# Record loading timestamp
load_timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

# Path to the dataset
data_file = PROJECT_ROOT / "data" / "rates_sample_100.csv"
df = pd.read_csv(data_file)

# Run validation with standard defaults
validator = RatesValidator()
res = validator.validate_batch(df)

# Separate counts for R-1, R-6, R-7, and R-8
r1_count = sum(1 for e in res.errors if e.error_code == "DUPLICATE_RATE_ID")
r6_count = sum(1 for e in res.errors if e.error_code == "DUPLICATE_PAIR_DATE_TYPE")
r7_count = sum(1 for w in res.warnings if w.error_code == "INVERTED_SPREAD_ANOMALY")
r8_count = sum(1 for w in res.warnings if w.error_code == "STALE_RATE_WARNING")

# Print Summary
print("=" * 60)
print(f"File Loaded At         : {load_timestamp}")
print(f"Total Rates Checked    : {res.total_records}")
print(f"Valid Rates            : {res.valid_records_count}")
print(f"Invalid Rates          : {res.invalid_records_count}")
print("-" * 60)
print("Rule-by-Rule Breakdown :")
print(f"  • R-1 Duplicate Rate IDs       : {r1_count}")
print(f"  • R-6 Duplicate Daily Quotes   : {r6_count}")
print(f"  • R-7 Inverted Spread Warnings : {r7_count} (affecting {r7_count // 2} pair-dates)")
print(f"  • R-8 Stale Rate Warnings      : {r8_count}")
print("=" * 60)

# Print Short, Simple List of Invalid Rows
if res.errors:
    print("\nInvalid Rates (Row Details):\n")
    for err in res.errors:
        row = df.iloc[err.row_index]
        rate_id = row.get("rate_id")
        pair = row.get("currency_pair")
        rtype = row.get("rate_type")

        # Map to concise explanation
        if err.error_code == "DUPLICATE_RATE_ID":
            short_reason = f"Duplicate Rate ID '{err.value}' (this ID was already used in an earlier row)."
        elif err.error_code == "DUPLICATE_PAIR_DATE_TYPE":
            short_reason = f"Duplicate quote: a '{rtype}' rate for '{pair}' already exists on this date."
        elif err.error_code == "INVALID_RATE_NON_POSITIVE":
            short_reason = "Exchange rate must be greater than zero."
        elif err.error_code == "INVALID_CURRENCY_PAIR_FORMAT":
            short_reason = f"Currency pair '{err.value}' format is invalid (must be 'AAA/BBB')."
        elif err.error_code == "UNSUPPORTED_CURRENCY_CODE":
            short_reason = f"Currency pair '{err.value}' contains an unapproved currency."
        elif err.error_code == "INVALID_RATE_TYPE":
            short_reason = f"Rate type '{err.value}' is invalid (must be 'buy' or 'sell')."
        else:
            short_reason = err.message

        print(f"• Row {err.row_index + 1} (Rate ID: {rate_id}, Pair: {pair}, Type: {rtype})")
        print(f"  Problem: {short_reason}\n")
else:
    print("\nAll rates look good! No errors found.")