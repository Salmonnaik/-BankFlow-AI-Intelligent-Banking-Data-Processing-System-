"""
BankFlow-AI Rates Validator
Component: Member 2 Responsibility
Validates foreign exchange (FX) rate records against business rules in BUSINESS_RULES.XLS:
- R-1 / RATE-1: Rate ID uniqueness and non-blank constraint
- R-2 / RATE-2: Currency Pair format (AAA/BBB) with valid ISO-4217 codes from Currency List
- R-3 / RATE-3: Rate Date validation (valid format and <= reference_date constraint)
- R-4 / RATE-4: Exchange Rate numeric and strictly positive (> 0.00)
- R-5 / RATE-5: Rate Type enum ('buy' or 'sell')
- R-6 / R-N6 / R-N7: Uniqueness of (currency_pair, rate_date, rate_type) within batch
- R-7 / R-N8: Spread check (sell_rate <= buy_rate for same pair & date, evaluated order-independently)
- R-8 / R-N9: Freshness check (flag stale rates older than threshold, non-fatal warning)
"""

from dataclasses import dataclass, field
from datetime import datetime, date
import re
from typing import Any, Dict, List, Optional, Set, Tuple, Union
import pandas as pd


@dataclass
class ValidationError:
    """Represents a validation issue (error or warning) found in a record."""
    row_index: int
    field_name: str
    error_code: str
    message: str
    value: Any = None
    is_warning: bool = False


@dataclass
class ValidationBatchResult:
    """Summary of batch validation results for Rates."""
    total_records: int = 0
    valid_records_count: int = 0
    invalid_records_count: int = 0
    errors: List[ValidationError] = field(default_factory=list)
    warnings: List[ValidationError] = field(default_factory=list)
    valid_rows: List[Dict[str, Any]] = field(default_factory=list)
    invalid_rows: List[Dict[str, Any]] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        """Returns True if there are zero fatal validation errors."""
        return self.invalid_records_count == 0


class RatesValidator:
    """
    Validates FX rates batches against documented specifications from BUSINESS_RULES.XLS.
    """

    # Complete 180-currency ISO-4217 catalog extracted directly from Currency List sheet
    DEFAULT_APPROVED_CURRENCIES: Set[str] = {
        'AED', 'AFN', 'ALL', 'AMD', 'ANG', 'AOA', 'ARS', 'AUD', 'AWG', 'AZN',
        'BAM', 'BBD', 'BDT', 'BGN', 'BHD', 'BIF', 'BMD', 'BND', 'BOB', 'BOV',
        'BRL', 'BSD', 'BTN', 'BWP', 'BYN', 'BZD', 'CAD', 'CDF', 'CHE', 'CHF',
        'CHW', 'CLF', 'CLP', 'CNY', 'COP', 'COU', 'CRC', 'CUC', 'CUP', 'CVE',
        'CZK', 'DJF', 'DKK', 'DOP', 'DZD', 'EGP', 'ERN', 'ETB', 'EUR', 'FJD',
        'FKP', 'GBP', 'GEL', 'GHS', 'GIP', 'GMD', 'GNF', 'GTQ', 'GYD', 'HKD',
        'HNL', 'HRK', 'HTG', 'HUF', 'IDR', 'ILS', 'INR', 'IQD', 'IRR', 'ISK',
        'JMD', 'JOD', 'JPY', 'KES', 'KGS', 'KHR', 'KMF', 'KPW', 'KRW', 'KWD',
        'KYD', 'KZT', 'LAK', 'LBP', 'LKR', 'LRD', 'LSL', 'LYD', 'MAD', 'MDL',
        'MGA', 'MKD', 'MMK', 'MNT', 'MOP', 'MRU', 'MUR', 'MVR', 'MWK', 'MXN',
        'MXV', 'MYR', 'MZN', 'NAD', 'NGN', 'NIO', 'NOK', 'NPR', 'NZD', 'OMR',
        'PAB', 'PEN', 'PGK', 'PHP', 'PKR', 'PLN', 'PYG', 'QAR', 'RON', 'RSD',
        'RUB', 'RWF', 'SAR', 'SBD', 'SCR', 'SDG', 'SEK', 'SGD', 'SHP', 'SLL',
        'SOS', 'SRD', 'SSP', 'STN', 'SVC', 'SYP', 'SZL', 'THB', 'TJS', 'TMT',
        'TND', 'TOP', 'TRY', 'TTD', 'TWD', 'TZS', 'UAH', 'UGX', 'USD', 'USN',
        'UYI', 'UYU', 'UYW', 'UZS', 'VED', 'VEF', 'VND', 'VUV', 'WST', 'XAF',
        'XAG', 'XAU', 'XBA', 'XBB', 'XBC', 'XBD', 'XCD', 'XDR', 'XOF', 'XPD',
        'XPF', 'XPT', 'XSU', 'XTS', 'XUA', 'XXX', 'YER', 'ZAR', 'ZMW', 'ZWL'
    }

    # R-5: Allowed Rate Types
    DEFAULT_RATE_TYPES: Set[str] = {"buy", "sell"}

    REQUIRED_FIELDS: List[str] = [
        "rate_id",
        "currency_pair",
        "rate_date",
        "exchange_rate",
        "rate_type"
    ]

    PAIR_PATTERN = re.compile(r"^[A-Z]{3}/[A-Z]{3}$")

    def __init__(
        self,
        approved_currencies: Optional[Set[str]] = None,
        approved_rate_types: Optional[Set[str]] = None,
        enforce_past_date: bool = False,
        reference_date: Optional[date] = None,
        stale_days_threshold: int = 7,
        enforce_spread_integrity: bool = False
    ):
        self.approved_currencies = approved_currencies or self.DEFAULT_APPROVED_CURRENCIES
        self.approved_rate_types = {
            t.lower() for t in (approved_rate_types or self.DEFAULT_RATE_TYPES)
        }
        self.enforce_past_date = enforce_past_date
        self.reference_date = reference_date  # If None, defaults to date.today() at runtime
        self.stale_days_threshold = stale_days_threshold
        self.enforce_spread_integrity = enforce_spread_integrity

    def _parse_date(self, raw_date: Any) -> Optional[date]:
        """Safely parses dates in standard ISO or common formats."""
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

    def validate_batch(
        self, data: Union[pd.DataFrame, List[Dict[str, Any]]]
    ) -> ValidationBatchResult:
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
        effective_reference_date = self.reference_date if self.reference_date is not None else date.today()

        seen_rate_ids: Set[str] = set()
        seen_pair_date_type: Set[Tuple[str, str, str]] = set()

        # Track quotes for Pass 2 (R-7 order-independent spread check)
        # Key: (currency_pair, rate_date) -> {'buy': [(row_idx, rate)], 'sell': [(row_idx, rate)]}
        pair_date_quotes: Dict[Tuple[str, str], Dict[str, List[Tuple[int, float]]]] = {}

        # Tracking per-row errors and warnings
        per_row_errors: Dict[int, List[ValidationError]] = {i: [] for i in range(len(records))}
        per_row_warnings: Dict[int, List[ValidationError]] = {i: [] for i in range(len(records))}

        # ==========================================
        # PASS 1: Row-level schema & business rules
        # ==========================================
        for idx, row in enumerate(records):
            row_errors = per_row_errors[idx]
            row_warnings = per_row_warnings[idx]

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

            # 2. R-1 / RATE-1: Literal rate_id uniqueness
            rid = row.get("rate_id")
            if rid and not pd.isna(rid) and str(rid).strip() != "":
                rid_str = str(rid).strip()
                if rid_str in seen_rate_ids:
                    row_errors.append(ValidationError(
                        row_index=idx,
                        field_name="rate_id",
                        error_code="DUPLICATE_RATE_ID",
                        message=f"Duplicate rate_id '{rid_str}' detected in batch.",
                        value=rid_str
                    ))
                else:
                    seen_rate_ids.add(rid_str)

            # 3. R-2 / RATE-2: Currency Pair Format & ISO Code Validation
            pair_val = row.get("currency_pair")
            clean_pair_str = ""
            if pair_val and not pd.isna(pair_val) and str(pair_val).strip() != "":
                clean_pair_str = str(pair_val).strip().upper()
                if not self.PAIR_PATTERN.match(clean_pair_str):
                    row_errors.append(ValidationError(
                        row_index=idx,
                        field_name="currency_pair",
                        error_code="INVALID_CURRENCY_PAIR_FORMAT",
                        message=f"Currency pair '{clean_pair_str}' must follow 'AAA/BBB' format.",
                        value=pair_val
                    ))
                    clean_pair_str = ""  # Invalid format, cannot split
                else:
                    base_curr, quote_curr = clean_pair_str.split("/")
                    if base_curr not in self.approved_currencies or quote_curr not in self.approved_currencies:
                        row_errors.append(ValidationError(
                            row_index=idx,
                            field_name="currency_pair",
                            error_code="UNSUPPORTED_CURRENCY_CODE",
                            message=f"Currencies in pair '{clean_pair_str}' must exist in ISO-4217 approved list.",
                            value=pair_val
                        ))

            # 4. R-4 / RATE-4: Exchange Rate Numeric and strictly > 0
            rate_val = row.get("exchange_rate")
            parsed_rate: Optional[float] = None
            if rate_val is not None and not pd.isna(rate_val):
                try:
                    parsed_rate = float(rate_val)
                    if parsed_rate <= 0.0:
                        row_errors.append(ValidationError(
                            row_index=idx,
                            field_name="exchange_rate",
                            error_code="INVALID_RATE_NON_POSITIVE",
                            message=f"Exchange rate must be strictly greater than zero. Received: {parsed_rate}",
                            value=rate_val
                        ))
                        parsed_rate = None
                except (ValueError, TypeError):
                    row_errors.append(ValidationError(
                        row_index=idx,
                        field_name="exchange_rate",
                        error_code="INVALID_RATE_NOT_NUMERIC",
                        message=f"Exchange rate must be numeric. Received: {rate_val}",
                        value=rate_val
                    ))
                    parsed_rate = None

            # 5. R-3 / RATE-3 & R-8 / R-N9: Rate Date Validation and Stale Flag
            date_val = row.get("rate_date")
            parsed_date: Optional[date] = None
            clean_date_str = ""
            if date_val is not None and not pd.isna(date_val):
                parsed_date = self._parse_date(date_val)
                if parsed_date is None:
                    row_errors.append(ValidationError(
                        row_index=idx,
                        field_name="rate_date",
                        error_code="INVALID_DATE_FORMAT",
                        message=f"Rate date '{date_val}' could not be parsed.",
                        value=date_val
                    ))
                else:
                    clean_date_str = parsed_date.strftime("%Y-%m-%d")
                    # R-3: past date check (<= reference_date)
                    if self.enforce_past_date and parsed_date > effective_reference_date:
                        row_errors.append(ValidationError(
                            row_index=idx,
                            field_name="rate_date",
                            error_code="FUTURE_DATED_RATE",
                            message=f"Rate date '{parsed_date}' must be in the past (<= {effective_reference_date}).",
                            value=date_val
                        ))
                    # R-8: Stale freshness check (relative to reference_date)
                    days_old = (effective_reference_date - parsed_date).days
                    if days_old > self.stale_days_threshold:
                        row_warnings.append(ValidationError(
                            row_index=idx,
                            field_name="rate_date",
                            error_code="STALE_RATE_WARNING",
                            message=f"Rate date '{parsed_date}' is older than {self.stale_days_threshold} days.",
                            value=date_val,
                            is_warning=True
                        ))

            # 6. R-5 / RATE-5: Rate Type Enum Check ('buy' or 'sell')
            rtype_val = row.get("rate_type")
            clean_rtype_str = ""
            if rtype_val and not pd.isna(rtype_val):
                clean_rtype_str = str(rtype_val).strip().lower()
                if clean_rtype_str not in self.approved_rate_types:
                    row_errors.append(ValidationError(
                        row_index=idx,
                        field_name="rate_type",
                        error_code="INVALID_RATE_TYPE",
                        message=f"Rate type '{clean_rtype_str}' must be either 'buy' or 'sell'.",
                        value=rtype_val
                    ))
                    clean_rtype_str = ""

            # 7. R-6 / R-N6 / R-N7: Unique (currency_pair, rate_date, rate_type) per day
            if clean_pair_str and clean_date_str and clean_rtype_str:
                tuple_key = (clean_pair_str, clean_date_str, clean_rtype_str)
                if tuple_key in seen_pair_date_type:
                    row_errors.append(ValidationError(
                        row_index=idx,
                        field_name="currency_pair",
                        error_code="DUPLICATE_PAIR_DATE_TYPE",
                        message=f"Duplicate quote for pair '{clean_pair_str}', date '{clean_date_str}', type '{clean_rtype_str}'.",
                        value=tuple_key
                    ))
                else:
                    seen_pair_date_type.add(tuple_key)

                # Store for Pass 2 spread verification if row has valid numeric rate
                if parsed_rate is not None:
                    pair_date_key = (clean_pair_str, clean_date_str)
                    if pair_date_key not in pair_date_quotes:
                        pair_date_quotes[pair_date_key] = {"buy": [], "sell": []}
                    pair_date_quotes[pair_date_key][clean_rtype_str].append((idx, parsed_rate))

        # ========================================================
        # PASS 2: Order-independent batch spread evaluation (R-7)
        # ========================================================
        for (pair, dt_str), quotes in pair_date_quotes.items():
            buy_list = quotes.get("buy", [])
            sell_list = quotes.get("sell", [])

            if buy_list and sell_list:
                for buy_idx, b_rate in buy_list:
                    for sell_idx, s_rate in sell_list:
                        if s_rate > b_rate:
                            msg = (
                                f"Inverted spread anomaly for {pair} on {dt_str}: "
                                f"sell rate ({s_rate}) exceeds buy rate ({b_rate})."
                            )
                            # Create warning/error for both affected quotes
                            for aff_idx, aff_rate in [(buy_idx, b_rate), (sell_idx, s_rate)]:
                                err = ValidationError(
                                    row_index=aff_idx,
                                    field_name="exchange_rate",
                                    error_code="INVERTED_SPREAD_ANOMALY",
                                    message=msg,
                                    value=aff_rate,
                                    is_warning=not self.enforce_spread_integrity
                                )
                                if self.enforce_spread_integrity:
                                    if not any(e.error_code == "INVERTED_SPREAD_ANOMALY" and e.row_index == aff_idx for e in per_row_errors[aff_idx]):
                                        per_row_errors[aff_idx].append(err)
                                else:
                                    if not any(w.error_code == "INVERTED_SPREAD_ANOMALY" and w.row_index == aff_idx for w in per_row_warnings[aff_idx]):
                                        per_row_warnings[aff_idx].append(err)

        # Assemble final results
        for idx, row in enumerate(records):
            row_errs = per_row_errors[idx]
            row_warns = per_row_warnings[idx]

            result.warnings.extend(row_warns)

            if len(row_errs) == 0:
                result.valid_records_count += 1
                result.valid_rows.append(row)
            else:
                result.invalid_records_count += 1
                result.invalid_rows.append(row)
                result.errors.extend(row_errs)

        return result