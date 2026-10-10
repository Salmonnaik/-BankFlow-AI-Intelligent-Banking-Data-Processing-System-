"""
BankFlow-AI Payments Anomaly Detector
Component: Member 2 Responsibility
Detects business and behavioral anomalies in payment records according to BUSINESS_RULES.XLS:
- P-N10: Completed payment without a corresponding Bank-Txn entry (reconciliation)
- P-N11: Pending payment older than 30 days (stale payment flag)
- P-N12: Payment amount significantly higher than historical average (statistical outlier)
- P-N13: Multiple payments to the same recipient within a short timeframe (velocity / fraud risk)
- P-N14: Payment to an unverified or first-time beneficiary (payee risk)
"""

from datetime import datetime, date
from typing import Any, Dict, List, Optional, Set, Tuple, Union
import pandas as pd

from src.validation.rates_validator import ValidationError, ValidationBatchResult


class PaymentsAnomalyDetector:
    """
    Evaluates payment records for rule-based anomalies documented in BUSINESS_RULES.XLS.
    Produces non-fatal anomaly warnings using the shared ValidationError interface.
    """

    def __init__(
        self,
        reference_date: Optional[date] = None,
        pending_stale_days: int = 30,
        amount_multiplier_threshold: float = 3.0,
        velocity_window_days: int = 1,
        velocity_count_threshold: int = 2,
        bank_txns_lookup: Optional[Set[Tuple[str, str, float]]] = None,
        historical_averages: Optional[Dict[str, float]] = None,
        verified_beneficiaries: Optional[Dict[str, Set[str]]] = None
    ):
        """
        Initializes the detector with configurable thresholds and external data dependencies.

        Args:
            reference_date: Fixed evaluation date for reproducible tests. Defaults to date.today().
            pending_stale_days: Threshold in days for P-N11 (default 30 days).
            amount_multiplier_threshold: Multiplier above historical average for P-N12 (default 3.0x).
            velocity_window_days: Timeframe window in days for P-N13 (default 1 day).
            velocity_count_threshold: Number of payments in window triggering P-N13 (default >= 2).
            bank_txns_lookup: Set of tuples (account_number, date_str, amount) from Bank-Txns master.
            historical_averages: Dict mapping account_number -> historical average amount.
            verified_beneficiaries: Dict mapping account_number -> set of verified ifsc_codes.
        """
        self.reference_date = reference_date if reference_date is not None else date.today()
        self.pending_stale_days = pending_stale_days
        self.amount_multiplier_threshold = amount_multiplier_threshold
        self.velocity_window_days = velocity_window_days
        self.velocity_count_threshold = velocity_count_threshold

        # External dependencies (injected)
        self.bank_txns_lookup = bank_txns_lookup
        self.historical_averages = historical_averages
        self.verified_beneficiaries = verified_beneficiaries

        # Diagnostic tracker for unavailable checks
        self.unavailable_checks: List[str] = []
        if self.bank_txns_lookup is None:
            self.unavailable_checks.append("P-N10 (Bank-Txns lookup not provided)")
        if self.historical_averages is None:
            self.unavailable_checks.append("P-N12 (Historical averages not provided)")
        if self.verified_beneficiaries is None:
            self.unavailable_checks.append("P-N14 (Verified beneficiaries not provided)")

    def _parse_date(self, raw_date: Any) -> Optional[date]:
        """Safely parses dates in standard banking formats."""
        if pd.isna(raw_date) or raw_date is None:
            return None
        if isinstance(raw_date, (datetime, pd.Timestamp)):
            return raw_date.date()
        if isinstance(raw_date, date):
            return raw_date

        val_str = str(raw_date).strip()
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%Y/%m/%d", "%d-%m-%Y"):
            try:
                return datetime.strptime(val_str, fmt).date()
            except ValueError:
                continue
        return None

    def detect_anomalies(
        self, data: Union[pd.DataFrame, List[Dict[str, Any]]]
    ) -> ValidationBatchResult:
        """
        Runs rule-based anomaly detection across a batch of payment records.
        """
        result = ValidationBatchResult()

        if data is None:
            return result

        if isinstance(data, pd.DataFrame):
            if data.empty:
                return result
            records = data.to_dict(orient="records")
        elif isinstance(data, list):
            if len(data) == 0:
                return result
            records = data
        else:
            raise TypeError("Input data must be a pandas DataFrame or a list of dictionaries.")

        result.total_records = len(records)
        anomalies: List[ValidationError] = []

        # Velocity tracker for P-N13:
        # Key: (account_number, ifsc_code) -> List of (row_index, parsed_date, payment_id)
        velocity_groups: Dict[Tuple[str, str], List[Tuple[int, date, str]]] = {}

        # PASS 1: Per-record rule evaluations
        for idx, row in enumerate(records):
            account = str(row.get("account_number", "")).strip()
            status = str(row.get("payment_status", "")).strip().lower()
            raw_amt = row.get("amount")
            ifsc = str(row.get("ifsc_code", "")).strip().upper() if row.get("ifsc_code") and not pd.isna(row.get("ifsc_code")) else ""
            parsed_date = self._parse_date(row.get("payment_date"))
            date_str = parsed_date.strftime("%Y-%m-%d") if parsed_date else ""

            # Safely parse amount
            amount: Optional[float] = None
            if raw_amt is not None and not pd.isna(raw_amt):
                try:
                    amount = float(raw_amt)
                except (ValueError, TypeError):
                    amount = None

            # Rule P-N10: Completed payment without a corresponding Bank-Txn entry
            if self.bank_txns_lookup is not None:
                if status == "completed" and amount is not None and date_str:
                    txn_key = (account, date_str, round(amount, 2))
                    if txn_key not in self.bank_txns_lookup:
                        anomalies.append(ValidationError(
                            row_index=idx,
                            field_name="payment_status",
                            error_code="P-N10_UNMATCHED_COMPLETED_PAYMENT",
                            message=(
                                f"Completed payment of {amount} on {date_str} for account {account} "
                                f"has no matching Bank-Txn entry."
                            ),
                            value=status,
                            is_warning=True
                        ))

            # Rule P-N11: Pending payment older than 30 days
            if status == "pending" and parsed_date is not None:
                days_pending = (self.reference_date - parsed_date).days
                if days_pending > self.pending_stale_days:
                    anomalies.append(ValidationError(
                        row_index=idx,
                        field_name="payment_date",
                        error_code="P-N11_STALE_PENDING_PAYMENT",
                        message=(
                            f"Pending payment is {days_pending} days old, exceeding the "
                            f"{self.pending_stale_days}-day stale threshold."
                        ),
                        value=row.get("payment_date"),
                        is_warning=True
                    ))

            # Rule P-N12: Payment amount significantly higher than historical average
            if self.historical_averages is not None:
                if account in self.historical_averages and amount is not None:
                    hist_avg = self.historical_averages[account]
                    if hist_avg > 0:
                        threshold = hist_avg * self.amount_multiplier_threshold
                        if amount > threshold:
                            anomalies.append(ValidationError(
                                row_index=idx,
                                field_name="amount",
                                error_code="P-N12_UNUSUAL_AMOUNT_SPIKE",
                                message=(
                                    f"Payment amount {amount} is significantly higher than historical average "
                                    f"{hist_avg:.2f} (> {self.amount_multiplier_threshold}x average of {threshold:.2f})."
                                ),
                                value=amount,
                                is_warning=True
                            ))

            # Rule P-N14: Payment to an unverified or first-time beneficiary
            if self.verified_beneficiaries is not None:
                if account and ifsc:
                    known_payees = self.verified_beneficiaries.get(account, set())
                    if ifsc not in known_payees:
                        anomalies.append(ValidationError(
                            row_index=idx,
                            field_name="ifsc_code",
                            error_code="P-N14_UNVERIFIED_BENEFICIARY",
                            message=(
                                f"Beneficiary IFSC {ifsc} is not in the verified/known beneficiary list "
                                f"for account {account}."
                            ),
                            value=ifsc,
                            is_warning=True
                        ))

            # Populate tracker for P-N13 velocity check
            if account and ifsc and parsed_date is not None:
                key = (account, ifsc)
                if key not in velocity_groups:
                    velocity_groups[key] = []
                pid = str(row.get("payment_id", f"row_{idx}"))
                velocity_groups[key].append((idx, parsed_date, pid))

        # PASS 2: Velocity check for P-N13
        for (acc, rec_ifsc), events in velocity_groups.items():
            if len(events) >= self.velocity_count_threshold:
                events_sorted = sorted(events, key=lambda x: x[1])
                for i in range(len(events_sorted)):
                    curr_idx, curr_date, _ = events_sorted[i]
                    cluster = [
                        ev for ev in events_sorted
                        if 0 <= (ev[1] - curr_date).days <= self.velocity_window_days
                    ]
                    if len(cluster) >= self.velocity_count_threshold:
                        if not any(a.row_index == curr_idx and a.error_code == "P-N13_PAYMENT_VELOCITY_SPIKE" for a in anomalies):
                            anomalies.append(ValidationError(
                                row_index=curr_idx,
                                field_name="payment_date",
                                error_code="P-N13_PAYMENT_VELOCITY_SPIKE",
                                message=(
                                    f"Rapid successive payment detected: {len(cluster)} payments to recipient "
                                    f"IFSC {rec_ifsc} within {self.velocity_window_days} day(s)."
                                ),
                                value=str(curr_date),
                                is_warning=True
                            ))

        # Assemble results: anomalies are reported as warnings, valid records preserved
        result.warnings = anomalies
        result.valid_records_count = result.total_records
        result.invalid_records_count = 0
        result.valid_rows = records

        return result