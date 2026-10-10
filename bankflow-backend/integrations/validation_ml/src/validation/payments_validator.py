"""
BankFlow-AI Payments Validator
Component: Member 2 Responsibility
Validates payment records against business rules in BUSINE~1.XLS:
- P-1 / PAY-1: Payment ID uniqueness and non-blank
- P-2 / PAY-2: Account Number foreign key reference check
- P-3 / PAY-3: Payment Date validation (must be valid past/present date)
- P-4 / PAY-4: Payment Method enum ('credit card', 'bank transfer', 'direct debit', 'wire')
- P-5 / PAY-5: Amount must be > 0.00
- P-6 / PAY-6: Currency must be in ISO-4217 approved list
- P-7 / PAY-7: Payment Status enum ('pending', 'completed', 'failed', 'cancelled')
- P-8 / PAY-8: Conditional IFSC: If Payment Method = 'bank transfer', IFSC Code is mandatory and must match ^[A-Z]{4}0[A-Z0-9]{6}$
"""

from dataclasses import dataclass, field
from datetime import datetime, date
import re
from typing import Any, Dict, List, Optional, Set, Union
import pandas as pd


@dataclass
class ValidationError:
    """Represents a single validation issue found in a record."""
    row_index: int
    field_name: str
    error_code: str
    message: str
    value: Any = None


@dataclass
class ValidationBatchResult:
    """Summary of batch validation results."""
    total_records: int = 0
    valid_records_count: int = 0
    invalid_records_count: int = 0
    errors: List[ValidationError] = field(default_factory=list)
    valid_rows: List[Dict[str, Any]] = field(default_factory=list)
    invalid_rows: List[Dict[str, Any]] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        """Returns True if all records passed validation."""
        return self.invalid_records_count == 0


class PaymentsValidator:
    """
    Validates payment rows against BUSINE~1.XLS business specifications.
    """

    # Approved ISO-4217 Currency List (Sheet: Currency List)
    DEFAULT_APPROVED_CURRENCIES: Set[str] = {
        "USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "SGD", "INR"
    }

    # P-4: Allowed Payment Methods
    DEFAULT_PAYMENT_METHODS: Set[str] = {
        "credit card", "bank transfer", "direct debit", "wire"
    }

    # P-7: Allowed Payment Statuses
    DEFAULT_PAYMENT_STATUSES: Set[str] = {
        "pending", "completed", "failed", "cancelled"
    }

    # Mandatory fields that can never be null
    REQUIRED_FIELDS: List[str] = [
        "payment_id",
        "account_number",
        "payment_date",
        "payment_method",
        "amount",
        "currency",
        "payment_status"
    ]

    # IFSC Regex: 4 letters (bank code), 5th char is '0', last 6 alphanumeric (branch)
    IFSC_PATTERN = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")

    def __init__(
        self,
        approved_currencies: Optional[Set[str]] = None,
        approved_payment_methods: Optional[Set[str]] = None,
        approved_payment_statuses: Optional[Set[str]] = None,
        account_whitelist: Optional[Set[str]] = None,
        ifsc_whitelist: Optional[Set[str]] = None,
        enforce_past_date: bool = False,
        reference_date: Optional[date] = None
    ):
        self.approved_currencies = approved_currencies or self.DEFAULT_APPROVED_CURRENCIES
        self.approved_payment_methods = {
            m.lower() for m in (approved_payment_methods or self.DEFAULT_PAYMENT_METHODS)
        }
        self.approved_payment_statuses = {
            s.lower() for s in (approved_payment_statuses or self.DEFAULT_PAYMENT_STATUSES)
        }
        self.account_whitelist = account_whitelist
        self.ifsc_whitelist = ifsc_whitelist
        self.enforce_past_date = enforce_past_date
        self.reference_date = reference_date or date.today()

    def _parse_date(self, raw_date: Any) -> Optional[date]:
        """Safely parses dates in common bank formats."""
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

    def validate_batch(self, data: Union[pd.DataFrame, List[Dict[str, Any]]]) -> ValidationBatchResult:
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
        seen_payment_ids: Set[str] = set()

        for idx, row in enumerate(records):
            row_errors: List[ValidationError] = []

            # 1. Required Fields Check
            for field in self.REQUIRED_FIELDS:
                val = row.get(field)
                if val is None or pd.isna(val) or (isinstance(val, str) and str(val).strip() == ""):
                    row_errors.append(ValidationError(
                        row_index=idx,
                        field_name=field,
                        error_code="MISSING_REQUIRED_FIELD",
                        message=f"Mandatory field '{field}' is missing or blank.",
                        value=val
                    ))

            # 2. P-1 / PAY-1: Payment ID Uniqueness
            pid = row.get("payment_id")
            if pid and not pd.isna(pid) and str(pid).strip() != "":
                pid_str = str(pid).strip()
                if pid_str in seen_payment_ids:
                    row_errors.append(ValidationError(
                        row_index=idx,
                        field_name="payment_id",
                        error_code="DUPLICATE_PAYMENT_ID",
                        message=f"Duplicate payment_id '{pid_str}' detected in batch.",
                        value=pid_str
                    ))
                else:
                    seen_payment_ids.add(pid_str)

            # 3. P-5 / PAY-5: Amount must be numeric and > 0.00
            amt_val = row.get("amount")
            if amt_val is not None and not pd.isna(amt_val):
                try:
                    amount = float(amt_val)
                    if amount <= 0.0:
                        row_errors.append(ValidationError(
                            row_index=idx,
                            field_name="amount",
                            error_code="INVALID_AMOUNT_NON_POSITIVE",
                            message=f"Amount must be strictly greater than zero. Received: {amount}",
                            value=amt_val
                        ))
                except (ValueError, TypeError):
                    row_errors.append(ValidationError(
                        row_index=idx,
                        field_name="amount",
                        error_code="INVALID_AMOUNT_NOT_NUMERIC",
                        message=f"Amount must be numeric. Received: {amt_val}",
                        value=amt_val
                    ))

            # 4. P-6 / PAY-6: ISO-4217 Currency Validation
            curr_val = row.get("currency")
            if curr_val and not pd.isna(curr_val):
                curr_str = str(curr_val).strip().upper()
                if curr_str not in self.approved_currencies:
                    row_errors.append(ValidationError(
                        row_index=idx,
                        field_name="currency",
                        error_code="UNSUPPORTED_CURRENCY",
                        message=f"Currency '{curr_str}' is not supported.",
                        value=curr_val
                    ))

            # 5. P-3 / PAY-3: Payment Date Format & Optional Past Date Check
            date_val = row.get("payment_date")
            if date_val is not None and not pd.isna(date_val):
                parsed_date = self._parse_date(date_val)
                if parsed_date is None:
                    row_errors.append(ValidationError(
                        row_index=idx,
                        field_name="payment_date",
                        error_code="INVALID_DATE_FORMAT",
                        message=f"Date '{date_val}' could not be parsed.",
                        value=date_val
                    ))
                elif self.enforce_past_date and parsed_date > self.reference_date:
                    row_errors.append(ValidationError(
                        row_index=idx,
                        field_name="payment_date",
                        error_code="FUTURE_DATED_PAYMENT",
                        message=f"Payment Date '{parsed_date}' must be in the past (<= {self.reference_date}).",
                        value=date_val
                    ))

            # 6. P-4 / PAY-4: Payment Method Enum Check
            method_val = row.get("payment_method")
            method_str = ""
            if method_val and not pd.isna(method_val):
                method_str = str(method_val).strip().lower()
                if method_str not in self.approved_payment_methods:
                    row_errors.append(ValidationError(
                        row_index=idx,
                        field_name="payment_method",
                        error_code="INVALID_PAYMENT_METHOD",
                        message=f"Payment method '{method_str}' is not supported.",
                        value=method_val
                    ))

            # 7. P-7 / PAY-7: Payment Status Enum Check
            status_val = row.get("payment_status")
            if status_val and not pd.isna(status_val):
                status_str = str(status_val).strip().lower()
                if status_str not in self.approved_payment_statuses:
                    row_errors.append(ValidationError(
                        row_index=idx,
                        field_name="payment_status",
                        error_code="INVALID_PAYMENT_STATUS",
                        message=f"Payment status '{status_str}' is invalid.",
                        value=status_val
                    ))

            # 8. P-8 / PAY-8: Conditional IFSC validation
            ifsc_val = row.get("ifsc_code")
            is_bank_transfer = (method_str == "bank transfer")

            if is_bank_transfer:
                if ifsc_val is None or pd.isna(ifsc_val) or str(ifsc_val).strip() == "":
                    row_errors.append(ValidationError(
                        row_index=idx,
                        field_name="ifsc_code",
                        error_code="MISSING_IFSC_FOR_BANK_TRANSFER",
                        message="IFSC code is required for bank transfers but was left empty.",
                        value=ifsc_val
                    ))
                else:
                    ifsc_str = str(ifsc_val).strip().upper()
                    if not self.IFSC_PATTERN.match(ifsc_str):
                        row_errors.append(ValidationError(
                            row_index=idx,
                            field_name="ifsc_code",
                            error_code="MALFORMED_IFSC_CODE",
                            message=(
                                f"Invalid IFSC code '{ifsc_str}'. An IFSC code must be exactly 11 characters "
                                f"(4 bank letters, a '0', and 6 branch characters), but got {len(ifsc_str)} characters."
                            ),
                            value=ifsc_val
                        ))
                    elif self.ifsc_whitelist is not None and ifsc_str not in self.ifsc_whitelist:
                        row_errors.append(ValidationError(
                            row_index=idx,
                            field_name="ifsc_code",
                            error_code="IFSC_NOT_FOUND_IN_MASTER",
                            message=f"IFSC code '{ifsc_str}' is not registered in the bank's master branch list.",
                            value=ifsc_val
                        ))
            elif ifsc_val is not None and not pd.isna(ifsc_val) and str(ifsc_val).strip() != "":
                ifsc_str = str(ifsc_val).strip().upper()
                if not self.IFSC_PATTERN.match(ifsc_str):
                    row_errors.append(ValidationError(
                        row_index=idx,
                        field_name="ifsc_code",
                        error_code="MALFORMED_IFSC_CODE",
                        message=(
                            f"Invalid IFSC code '{ifsc_str}'. An IFSC code must be exactly 11 characters "
                            f"(4 bank letters, a '0', and 6 branch characters), but got {len(ifsc_str)} characters."
                        ),
                        value=ifsc_val
                    ))

            # 9. P-2 / PAY-2: Account Whitelist Reference Check
            if self.account_whitelist is not None:
                acc_val = row.get("account_number")
                if acc_val and not pd.isna(acc_val):
                    acc_str = str(acc_val).strip()
                    if acc_str not in self.account_whitelist:
                        row_errors.append(ValidationError(
                            row_index=idx,
                            field_name="account_number",
                            error_code="ACCOUNT_NOT_FOUND",
                            message=f"Account number '{acc_str}' does not exist in master records.",
                            value=acc_val
                        ))

            # Partition into clean or invalid
            if len(row_errors) == 0:
                result.valid_records_count += 1
                result.valid_rows.append(row)
            else:
                result.invalid_records_count += 1
                result.invalid_rows.append(row)
                result.errors.extend(row_errors)

        return result