"""Generates 5 sample files (CSV, JSON, Excel, a bad-schema file, a corrupt file) for testing uploads.

Usage: python scripts/make_sample_files.py [output_dir]
"""
import json
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

TYPES = ["credit", "debit", "transfer", "payment", "withdrawal", "deposit"]


def make_rows(n: int, prefix: str, seed: int, *, dirty: bool = False) -> list[dict]:
    rnd = random.Random(seed)
    base = datetime(2026, 9, 1, tzinfo=timezone.utc)
    rows = []
    for i in range(n):
        ts = base + timedelta(minutes=rnd.randint(8 * 60, 20 * 60) + i * 37)
        rows.append({
            "transaction_id": f"{prefix}-{i:05d}",
            "account_number": str(rnd.randint(10**9, 10**10 - 1)),
            "amount": f"{rnd.lognormvariate(5, 0.8):.2f}",
            "currency": rnd.choice(["USD", "EUR", "GBP", "INR"]),
            "transaction_timestamp": ts.isoformat(),
            "transaction_type": rnd.choice(TYPES),
        })
    if dirty:
        rows[3]["currency"] = "usd"                      # case fix
        rows[7]["currency"] = "$"                        # reference lookup
        rows[11]["transaction_type"] = "debbit"          # fuzzy match
        rows[15]["amount"] = "1,250.75"                  # separator
        rows[19]["transaction_timestamp"] = "15/09/2026 10:30:00"  # non-ISO
        rows[23]["account_number"] = "1234-5678-90"      # separators
        rows[27]["amount"] = "abc"                       # unfixable
        rows[31]["transaction_id"] = rows[30]["transaction_id"]  # duplicate id
        rows[35]["account_number"] = "12"                # invalid
        rows[40]["amount"] = "9500000.00"                # anomaly
        rows[41]["amount"] = "8800000.00"
    return rows


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(make_rows(400, "CSV", 1, dirty=True)).to_csv(out / "branch_a_transactions.csv", index=False)
    (out / "branch_b_transactions.json").write_text(json.dumps({"transactions": make_rows(250, "JSN", 2)}))
    pd.DataFrame(make_rows(300, "XLS", 3, dirty=True)).to_excel(out / "branch_c_transactions.xlsx", index=False)
    pd.DataFrame([{"id": 1, "foo": "bar"}]).to_csv(out / "bad_schema.csv", index=False)
    (out / "corrupt.json").write_text('{"transactions": [ {"transaction_id": ')
    print(f"Wrote 5 sample files to {out.resolve()}")


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "sample_data"))
