"""Pure validation logic: no database, no I/O. Takes raw string rows, returns issues and normalized values."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from difflib import get_close_matches

REQUIRED_COLUMNS = [
    "transaction_id", "account_number", "amount", "currency", "transaction_timestamp", "transaction_type",
]

COLUMN_ALIASES: dict[str, set[str]] = {
    "transaction_id": {"transaction_id", "txn_id", "txn_ref", "transactionid", "reference", "ref"},
    "account_number": {"account_number", "account", "account_no", "account_reference", "acct", "acct_no"},
    "amount": {"amount", "amt", "value", "transaction_amount"},
    "currency": {"currency", "ccy", "currency_code"},
    "transaction_timestamp": {"transaction_timestamp", "timestamp", "date", "transaction_date", "datetime", "txn_date"},
    "transaction_type": {"transaction_type", "type", "txn_type"},
}

VALID_CURRENCIES = {
    "USD", "EUR", "GBP", "INR", "JPY", "CNY", "AUD", "CAD", "CHF", "SGD", "HKD", "NZD", "AED", "SAR", "ZAR",
    "SEK", "NOK", "DKK", "MXN", "BRL",
}
CURRENCY_REFERENCE = {
    "$": "USD", "US$": "USD", "DOLLAR": "USD", "DOLLARS": "USD", "US DOLLAR": "USD",
    "€": "EUR", "EURO": "EUR", "EUROS": "EUR",
    "£": "GBP", "POUND": "GBP", "POUNDS": "GBP", "STERLING": "GBP",
    "₹": "INR", "RS": "INR", "RUPEE": "INR", "RUPEES": "INR", "INR.": "INR",
    "¥": "JPY", "YEN": "JPY",
}
VALID_TYPES = {"credit", "debit", "transfer", "payment", "withdrawal", "deposit", "refund", "fee"}

_ACCOUNT_RE = re.compile(r"^\d{6,20}$")
_TS_FORMATS = [
    ("%d/%m/%Y %H:%M:%S", 0.80), ("%d/%m/%Y %H:%M", 0.80), ("%d/%m/%Y", 0.80),
    ("%d-%m-%Y %H:%M:%S", 0.85), ("%d-%m-%Y", 0.85),
    ("%Y/%m/%d %H:%M:%S", 0.92), ("%Y/%m/%d", 0.92),
    ("%Y-%m-%d %H:%M:%S", 0.97), ("%Y-%m-%d %H:%M", 0.97), ("%Y-%m-%d", 0.95),
    ("%d %b %Y %H:%M:%S", 0.90), ("%d %b %Y", 0.90),
]


@dataclass
class Suggestion:
    value: str
    confidence: float
    method: str  # reference_lookup | fuzzy_match | format_normalization
    explanation: str


@dataclass
class Issue:
    field: str
    original: str | None
    code: str
    message: str
    severity: str
    suggestion: Suggestion | None = None


@dataclass
class RowResult:
    row_number: int
    issues: list[Issue] = field(default_factory=list)
    # normalized values, populated for every field that parsed
    transaction_id: str = ""
    account_number: str = ""
    amount: Decimal | None = None
    currency: str = ""
    timestamp: datetime | None = None
    transaction_type: str = ""

    @property
    def valid(self) -> bool:
        return not self.issues


def normalize_header(name: str) -> str:
    return re.sub(r"[\s\-]+", "_", str(name).strip().lower())


def map_columns(columns: list[str]) -> tuple[dict[str, str], list[str]]:
    """Returns ({canonical: actual_column}, [missing canonical names])."""
    mapping: dict[str, str] = {}
    for col in columns:
        norm = normalize_header(col)
        for canonical, aliases in COLUMN_ALIASES.items():
            if norm in aliases and canonical not in mapping:
                mapping[canonical] = col
    missing = [c for c in REQUIRED_COLUMNS if c not in mapping]
    return mapping, missing


def mask_account(value: str | None) -> str:
    digits = re.sub(r"\D", "", value or "")
    if not digits:
        return ""
    return "X" * max(len(digits) - 4, 4) + digits[-4:]


def _clean(value) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    return "" if text.lower() in {"nan", "none", "null", "nat"} else text


def parse_timestamp(text: str) -> tuple[datetime | None, float, bool]:
    """Returns (datetime, confidence, was_exact_iso)."""
    candidate = text.strip()
    try:
        iso = datetime.fromisoformat(candidate.replace("Z", "+00:00"))
        if iso.tzinfo is None:
            iso = iso.replace(tzinfo=timezone.utc)
        return iso.astimezone(timezone.utc), 1.0, True
    except ValueError:
        pass
    for fmt, confidence in _TS_FORMATS:
        try:
            return datetime.strptime(candidate, fmt).replace(tzinfo=timezone.utc), confidence, False
        except ValueError:
            continue
    return None, 0.0, False


def validate_row(raw: dict[str, str], row_number: int, other_ids: set[str], *, now: datetime | None = None) -> RowResult:
    """`raw` is keyed by canonical column names. `other_ids` = transaction ids already seen elsewhere in the file."""
    now = now or datetime.now(timezone.utc)
    res = RowResult(row_number=row_number)

    # --- transaction_id
    tid = _clean(raw.get("transaction_id"))
    res.transaction_id = tid
    if not tid:
        res.issues.append(Issue("transaction_id", tid or None, "MISSING_TRANSACTION_ID",
                                "Transaction ID is missing.", "high"))
    elif tid in other_ids:
        res.issues.append(Issue("transaction_id", tid, "DUPLICATE_TRANSACTION_ID",
                                f"Transaction ID '{tid}' appears more than once in this file.", "high"))

    # --- account
    acct_raw = _clean(raw.get("account_number"))
    if not acct_raw:
        res.issues.append(Issue("account_number", None, "MISSING_ACCOUNT", "Account number is missing.", "high"))
    else:
        stripped = re.sub(r"[\s\-]", "", acct_raw)
        if _ACCOUNT_RE.match(acct_raw):
            res.account_number = acct_raw
        elif _ACCOUNT_RE.match(stripped):
            res.issues.append(Issue(
                "account_number", acct_raw, "ACCOUNT_FORMAT",
                "Account number contains spaces or dashes.", "low",
                Suggestion(stripped, 0.95, "format_normalization", "Removed spaces and dashes from the account number."),
            ))
        else:
            res.issues.append(Issue("account_number", acct_raw, "INVALID_ACCOUNT_NUMBER",
                                    "Account number must be 6-20 digits.", "high"))

    # --- amount
    amt_raw = _clean(raw.get("amount"))
    if not amt_raw:
        res.issues.append(Issue("amount", None, "MISSING_AMOUNT", "Amount is missing.", "critical"))
    else:
        cleaned = re.sub(r"[,\s]", "", amt_raw)
        cleaned_no_sym = re.sub(r"^[^\d\-+.]+|[^\d.]+$", "", cleaned)
        parsed: Decimal | None = None
        try:
            parsed = Decimal(amt_raw)
            if not parsed.is_finite():
                parsed = None
        except InvalidOperation:
            parsed = None
        if parsed is not None:
            if parsed <= 0:
                res.issues.append(Issue("amount", amt_raw, "AMOUNT_NOT_POSITIVE",
                                        "Amount must be greater than zero.", "high"))
            else:
                res.amount = parsed
        else:
            try:
                alt = Decimal(cleaned_no_sym)
                if not alt.is_finite() or alt <= 0:
                    raise InvalidOperation
                res.issues.append(Issue(
                    "amount", amt_raw, "AMOUNT_FORMAT",
                    "Amount contains thousands separators or currency symbols.", "medium",
                    Suggestion(format(alt, "f"), 0.93, "format_normalization",
                               "Removed separators and symbols to give a plain decimal amount."),
                ))
            except InvalidOperation:
                res.issues.append(Issue("amount", amt_raw, "INVALID_AMOUNT", "Amount is not a valid number.", "critical"))

    # --- currency
    cur_raw = _clean(raw.get("currency"))
    if not cur_raw:
        res.issues.append(Issue("currency", None, "MISSING_CURRENCY", "Currency is missing.", "high"))
    elif cur_raw in VALID_CURRENCIES:
        res.currency = cur_raw
    else:
        upper = cur_raw.upper()
        suggestion: Suggestion | None = None
        if upper in VALID_CURRENCIES:
            suggestion = Suggestion(upper, 0.98, "format_normalization", "Currency codes must be upper case.")
        elif upper in CURRENCY_REFERENCE:
            suggestion = Suggestion(CURRENCY_REFERENCE[upper], 0.90, "reference_lookup",
                                    f"'{cur_raw}' maps to {CURRENCY_REFERENCE[upper]} in the currency reference table.")
        else:
            close = get_close_matches(upper, sorted(VALID_CURRENCIES), n=1, cutoff=0.6)
            if close:
                ratio = _ratio(upper, close[0])
                suggestion = Suggestion(close[0], round(min(ratio, 0.89), 2), "fuzzy_match",
                                        f"'{cur_raw}' is closest to the ISO code {close[0]}.")
        res.issues.append(Issue("currency", cur_raw, "INVALID_CURRENCY",
                                f"'{cur_raw}' is not a supported ISO 4217 currency code.", "medium", suggestion))

    # --- timestamp
    ts_raw = _clean(raw.get("transaction_timestamp"))
    if not ts_raw:
        res.issues.append(Issue("transaction_timestamp", None, "MISSING_TIMESTAMP", "Timestamp is missing.", "high"))
    else:
        parsed_ts, confidence, exact = parse_timestamp(ts_raw)
        if parsed_ts is None:
            res.issues.append(Issue("transaction_timestamp", ts_raw, "INVALID_TIMESTAMP",
                                    "Timestamp is not in a recognised date format.", "high"))
        elif not exact:
            res.issues.append(Issue(
                "transaction_timestamp", ts_raw, "TIMESTAMP_FORMAT",
                "Timestamp is not ISO 8601.", "low",
                Suggestion(parsed_ts.isoformat(), confidence, "format_normalization",
                           "Converted to ISO 8601 (UTC)." + (" Day/month order was assumed to be day first." if confidence <= 0.85 else "")),
            ))
        elif parsed_ts > now + timedelta(days=1):
            res.issues.append(Issue("transaction_timestamp", ts_raw, "FUTURE_TIMESTAMP",
                                    "Timestamp is in the future.", "medium"))
        else:
            res.timestamp = parsed_ts

    # --- type
    type_raw = _clean(raw.get("transaction_type"))
    if not type_raw:
        res.issues.append(Issue("transaction_type", None, "MISSING_TYPE", "Transaction type is missing.", "medium"))
    elif type_raw in VALID_TYPES:
        res.transaction_type = type_raw
    else:
        lower = type_raw.lower()
        suggestion = None
        if lower in VALID_TYPES:
            suggestion = Suggestion(lower, 0.98, "format_normalization", "Transaction types are lower case.")
        else:
            close = get_close_matches(lower, sorted(VALID_TYPES), n=1, cutoff=0.7)
            if close:
                suggestion = Suggestion(close[0], round(min(_ratio(lower, close[0]), 0.89), 2), "fuzzy_match",
                                        f"'{type_raw}' is closest to the known type '{close[0]}'.")
        res.issues.append(Issue("transaction_type", type_raw, "INVALID_TRANSACTION_TYPE",
                                f"'{type_raw}' is not a known transaction type.", "medium", suggestion))
    return res


def _ratio(a: str, b: str) -> float:
    from difflib import SequenceMatcher

    return SequenceMatcher(None, a, b).ratio()
