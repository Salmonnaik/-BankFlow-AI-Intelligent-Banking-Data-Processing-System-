"""
Unit tests for RatesValidator (Member 2 component).
Tests cover all applicable rules from BUSINESS_RULES.XLS:
- R-1: Rate ID literal uniqueness
- R-2: Currency pair format and complete ISO-4217 catalog lookup
- R-3: Date parsing and past/future date validation against explicit reference_date
- R-4: Numeric and positivity checks on exchange rates
- R-5: Allowed rate types ('buy' or 'sell')
- R-6: Independent check for duplicate (currency_pair, rate_date, rate_type) combinations
- R-7: Order-independent buy/sell spread check (sell <= buy) tested in both row arrival orders
- R-8: Freshness window warnings against explicit reference_date and fresh rate verification
- Empty inputs and missing required columns
"""

import pytest
import pandas as pd
from datetime import date, timedelta
from src.validation.rates_validator import RatesValidator


@pytest.fixture
def validator():
    """Default RatesValidator instance."""
    return RatesValidator()


@pytest.fixture
def valid_rate_row():
    """A single clean rate record matching dataset schema."""
    return {
        "rate_id": "RATE-2024-03-15-01",
        "currency_pair": "USD/EUR",
        "rate_date": "2024-03-15",
        "exchange_rate": 1.08542100,
        "rate_type": "buy"
    }


def test_valid_rate(validator, valid_rate_row):
    """Rule validation: completely valid FX rate record."""
    result = validator.validate_batch([valid_rate_row])
    assert result.is_valid is True
    assert result.valid_records_count == 1
    assert result.invalid_records_count == 0
    assert len(result.errors) == 0


def test_empty_input(validator):
    """Rule validation: handles empty datasets gracefully."""
    assert validator.validate_batch([]).total_records == 0
    assert validator.validate_batch(pd.DataFrame()).total_records == 0
    assert validator.validate_batch(None).total_records == 0


def test_missing_required_fields(validator, valid_rate_row):
    """Rule validation: required fields must not be missing or blank."""
    row = valid_rate_row.copy()
    row["exchange_rate"] = None
    del row["currency_pair"]

    result = validator.validate_batch([row])
    assert result.is_valid is False
    assert result.invalid_records_count == 1

    error_fields = {e.field_name for e in result.errors}
    assert "exchange_rate" in error_fields
    assert "currency_pair" in error_fields


def test_r1_duplicate_literal_rate_id(validator, valid_rate_row):
    """R-1: Rate-ID must be unique. Even if pair/type are different, duplicate ID fails."""
    row1 = valid_rate_row.copy()
    row1["rate_id"] = "RATE-DUP-100"
    row1["rate_type"] = "buy"

    row2 = valid_rate_row.copy()
    row2["rate_id"] = "RATE-DUP-100"  # Duplicate literal ID
    row2["rate_type"] = "sell"       # Different type, but same ID -> must fail R-1

    result = validator.validate_batch([row1, row2])
    assert result.valid_records_count == 1
    assert result.invalid_records_count == 1
    dup_errors = [e for e in result.errors if e.error_code == "DUPLICATE_RATE_ID"]
    assert len(dup_errors) == 1
    assert dup_errors[0].row_index == 1


def test_r6_duplicate_pair_date_type_independent_of_rate_id(validator, valid_rate_row):
    """R-6: Duplicate (currency_pair, rate_date, rate_type) must fail even if Rate IDs are different."""
    quote1 = valid_rate_row.copy()
    quote1["rate_id"] = "RATE-ID-AAA"
    quote1["currency_pair"] = "USD/INR"
    quote1["rate_date"] = "2024-03-15"
    quote1["rate_type"] = "buy"

    quote2 = valid_rate_row.copy()
    quote2["rate_id"] = "RATE-ID-BBB"  # Unique Rate ID
    quote2["currency_pair"] = "USD/INR" # Same pair
    quote2["rate_date"] = "2024-03-15"   # Same date
    quote2["rate_type"] = "buy"          # Same type -> duplicate quote per R-6

    result = validator.validate_batch([quote1, quote2])
    assert result.valid_records_count == 1
    assert result.invalid_records_count == 1
    r6_errors = [e for e in result.errors if e.error_code == "DUPLICATE_PAIR_DATE_TYPE"]
    assert len(r6_errors) == 1
    assert r6_errors[0].row_index == 1


def test_r2_invalid_currency_pair_format(validator, valid_rate_row):
    """R-2: Currency pair must strictly follow 'AAA/BBB' format."""
    # Missing slash
    row1 = valid_rate_row.copy()
    row1["rate_id"] = "RATE-FMT-1"
    row1["currency_pair"] = "USDEUR"
    res1 = validator.validate_batch([row1])
    assert res1.is_valid is False
    assert res1.errors[0].error_code == "INVALID_CURRENCY_PAIR_FORMAT"

    # Too short
    row2 = valid_rate_row.copy()
    row2["rate_id"] = "RATE-FMT-2"
    row2["currency_pair"] = "US/EUR"
    res2 = validator.validate_batch([row2])
    assert res2.is_valid is False
    assert res2.errors[0].error_code == "INVALID_CURRENCY_PAIR_FORMAT"


def test_r2_unsupported_currency_code(validator, valid_rate_row):
    """R-2: Both currencies must exist in the 180-code ISO-4217 catalogue from Currency List."""
    row = valid_rate_row.copy()
    row["currency_pair"] = "USD/ZZZ"  # ZZZ not in Currency List

    result = validator.validate_batch([row])
    assert result.is_valid is False
    assert result.errors[0].error_code == "UNSUPPORTED_CURRENCY_CODE"


def test_r4_zero_negative_and_non_numeric_rates(validator, valid_rate_row):
    """R-4: Exchange rate must be strictly positive and numeric."""
    zero_row = valid_rate_row.copy()
    zero_row["rate_id"] = "RATE-ZERO"
    zero_row["exchange_rate"] = 0.0

    neg_row = valid_rate_row.copy()
    neg_row["rate_id"] = "RATE-NEG"
    neg_row["exchange_rate"] = -1.25

    str_row = valid_rate_row.copy()
    str_row["rate_id"] = "RATE-NAN"
    str_row["exchange_rate"] = "not-a-number"

    result = validator.validate_batch([zero_row, neg_row, str_row])
    assert result.invalid_records_count == 3
    error_codes = {e.error_code for e in result.errors}
    assert "INVALID_RATE_NON_POSITIVE" in error_codes
    assert "INVALID_RATE_NOT_NUMERIC" in error_codes


def test_r3_date_parsing_and_future_date_with_explicit_reference():
    """R-3: Date parsing and future date constraint against explicit reference_date."""
    explicit_ref = date(2024, 3, 15)
    validator_with_past_check = RatesValidator(
        enforce_past_date=True,
        reference_date=explicit_ref
    )

    # Valid past date (equal to reference date)
    valid_row = {
        "rate_id": "RATE-PAST",
        "currency_pair": "USD/EUR",
        "rate_date": "2024-03-15",
        "exchange_rate": 1.08,
        "rate_type": "buy"
    }
    assert validator_with_past_check.validate_batch([valid_row]).is_valid is True

    # Future date rejected when enforced (> 2024-03-15)
    future_row = valid_row.copy()
    future_row["rate_id"] = "RATE-FUTURE"
    future_row["rate_date"] = "2024-03-20"
    res_future = validator_with_past_check.validate_batch([future_row])
    assert res_future.is_valid is False
    assert res_future.errors[0].error_code == "FUTURE_DATED_RATE"

    # Unparseable date format
    bad_date_row = valid_row.copy()
    bad_date_row["rate_id"] = "RATE-BADDATE"
    bad_date_row["rate_date"] = "invalid-date"
    res_bad = validator_with_past_check.validate_batch([bad_date_row])
    assert res_bad.is_valid is False
    assert res_bad.errors[0].error_code == "INVALID_DATE_FORMAT"


def test_r5_invalid_rate_type(validator, valid_rate_row):
    """R-5: Rate Type must be either 'buy' or 'sell'."""
    row = valid_rate_row.copy()
    row["rate_type"] = "mid"

    result = validator.validate_batch([row])
    assert result.is_valid is False
    assert result.errors[0].error_code == "INVALID_RATE_TYPE"


def test_r7_spread_order_independence_buy_first(valid_rate_row):
    """R-7: Inverted spread (sell > buy) flagged order-independently when 'buy' row appears first."""
    validator_spread = RatesValidator(enforce_spread_integrity=False)

    buy_quote = valid_rate_row.copy()
    buy_quote["rate_id"] = "RATE-BUY-1"
    buy_quote["rate_type"] = "buy"
    buy_quote["exchange_rate"] = 80.0

    sell_quote = valid_rate_row.copy()
    sell_quote["rate_id"] = "RATE-SELL-1"
    sell_quote["rate_type"] = "sell"
    sell_quote["exchange_rate"] = 85.0  # sell (85) > buy (80) -> inverted spread

    res = validator_spread.validate_batch([buy_quote, sell_quote])
    assert res.is_valid is True  # Non-fatal warning by default
    spread_warns = [w for w in res.warnings if w.error_code == "INVERTED_SPREAD_ANOMALY"]
    assert len(spread_warns) == 2  # Reported on both affected quotes
    assert {w.row_index for w in spread_warns} == {0, 1}


def test_r7_spread_order_independence_sell_first(valid_rate_row):
    """R-7: Inverted spread (sell > buy) flagged identically when 'sell' row appears first."""
    validator_spread = RatesValidator(enforce_spread_integrity=False)

    sell_quote = valid_rate_row.copy()
    sell_quote["rate_id"] = "RATE-SELL-1"
    sell_quote["rate_type"] = "sell"
    sell_quote["exchange_rate"] = 85.0  # sell (85) > buy (80)

    buy_quote = valid_rate_row.copy()
    buy_quote["rate_id"] = "RATE-BUY-1"
    buy_quote["rate_type"] = "buy"
    buy_quote["exchange_rate"] = 80.0

    res = validator_spread.validate_batch([sell_quote, buy_quote])
    assert res.is_valid is True
    spread_warns = [w for w in res.warnings if w.error_code == "INVERTED_SPREAD_ANOMALY"]
    assert len(spread_warns) == 2  # Reported on both affected quotes
    assert {w.row_index for w in spread_warns} == {0, 1}


def test_r7_normal_spread_no_anomaly(valid_rate_row):
    """R-7: Normal spread where sell <= buy produces no spread anomaly."""
    validator_spread = RatesValidator()

    buy_quote = valid_rate_row.copy()
    buy_quote["rate_id"] = "RATE-BUY-OK"
    buy_quote["rate_type"] = "buy"
    buy_quote["exchange_rate"] = 85.0

    sell_quote = valid_rate_row.copy()
    sell_quote["rate_id"] = "RATE-SELL-OK"
    sell_quote["rate_type"] = "sell"
    sell_quote["exchange_rate"] = 80.0  # sell (80) <= buy (85) -> normal

    res = validator_spread.validate_batch([buy_quote, sell_quote])
    spread_warns = [w for w in res.warnings if w.error_code == "INVERTED_SPREAD_ANOMALY"]
    assert len(spread_warns) == 0


def test_r8_stale_rate_warning_and_fresh_rate():
    """R-8: Rates older than threshold trigger non-fatal warning; fresh rates do not."""
    explicit_ref = date(2024, 3, 20)
    validator_freshness = RatesValidator(
        reference_date=explicit_ref,
        stale_days_threshold=7
    )

    # 1. Fresh rate: date is 2024-03-18 (2 days old <= 7) -> No warning
    fresh_row = {
        "rate_id": "RATE-FRESH",
        "currency_pair": "USD/EUR",
        "rate_date": "2024-03-18",
        "exchange_rate": 1.08,
        "rate_type": "buy"
    }
    res_fresh = validator_freshness.validate_batch([fresh_row])
    assert res_fresh.is_valid is True
    assert len(res_fresh.warnings) == 0

    # 2. Stale rate: date is 2024-03-10 (10 days old > 7) -> STALE_RATE_WARNING
    stale_row = {
        "rate_id": "RATE-STALE",
        "currency_pair": "USD/EUR",
        "rate_date": "2024-03-10",
        "exchange_rate": 1.08,
        "rate_type": "buy"
    }
    res_stale = validator_freshness.validate_batch([stale_row])
    assert res_stale.is_valid is True  # Stale rate is non-fatal
    assert len(res_stale.warnings) == 1
    assert res_stale.warnings[0].error_code == "STALE_RATE_WARNING"


def test_mixed_batch(validator, valid_rate_row):
    """Verifies batch with a mixture of valid and invalid rows."""
    good_row = valid_rate_row.copy()
    good_row["rate_id"] = "RATE-GOOD"

    bad_row = valid_rate_row.copy()
    bad_row["rate_id"] = "RATE-BAD"
    bad_row["exchange_rate"] = -5.0

    result = validator.validate_batch([good_row, bad_row])
    assert result.total_records == 2
    assert result.valid_records_count == 1
    assert result.invalid_records_count == 1
    assert len(result.valid_rows) == 1
    assert len(result.invalid_rows) == 1