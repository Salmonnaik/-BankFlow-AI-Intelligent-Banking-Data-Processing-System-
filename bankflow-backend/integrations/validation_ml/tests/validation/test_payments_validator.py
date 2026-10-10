"""
Unit tests for PaymentsValidator (Member 2 component).
Tests cover actual dataset columns and BUSINE~1.XLS business rules.
"""

import pytest
import pandas as pd
from datetime import date
from src.validation.payments_validator import PaymentsValidator


@pytest.fixture
def validator():
    return PaymentsValidator()


@pytest.fixture
def valid_payment_row():
    return {
        "payment_id": "PAY343046650101",
        "account_number": "2657832927",
        "payment_date": "2024-09-01",
        "payment_method": "direct debit",
        "amount": 58686.74,
        "currency": "EUR",
        "payment_status": "completed",
        "ifsc_code": None
    }


def test_valid_payment(validator, valid_payment_row):
    result = validator.validate_batch([valid_payment_row])
    assert result.is_valid is True
    assert result.valid_records_count == 1
    assert result.invalid_records_count == 0
    assert len(result.errors) == 0


def test_empty_input(validator):
    assert validator.validate_batch([]).total_records == 0
    assert validator.validate_batch(pd.DataFrame()).total_records == 0
    assert validator.validate_batch(None).total_records == 0


def test_missing_required_fields(validator, valid_payment_row):
    row = valid_payment_row.copy()
    row["amount"] = None
    del row["currency"]

    result = validator.validate_batch([row])
    assert result.is_valid is False
    assert result.invalid_records_count == 1

    error_fields = {e.field_name for e in result.errors}
    assert "amount" in error_fields
    assert "currency" in error_fields


def test_duplicate_payment_ids(validator, valid_payment_row):
    row1 = valid_payment_row.copy()
    row2 = valid_payment_row.copy()
    row2["amount"] = 300.00

    result = validator.validate_batch([row1, row2])
    assert result.invalid_records_count == 1
    assert result.valid_records_count == 1
    dup_errors = [e for e in result.errors if e.error_code == "DUPLICATE_PAYMENT_ID"]
    assert len(dup_errors) == 1
    assert dup_errors[0].row_index == 1


def test_zero_and_negative_amounts(validator, valid_payment_row):
    zero_row = valid_payment_row.copy()
    zero_row["payment_id"] = "PAY-ZERO"
    zero_row["amount"] = 0.0

    neg_row = valid_payment_row.copy()
    neg_row["payment_id"] = "PAY-NEG"
    neg_row["amount"] = -45.50

    result = validator.validate_batch([zero_row, neg_row])
    assert result.invalid_records_count == 2
    assert all(e.error_code == "INVALID_AMOUNT_NON_POSITIVE" for e in result.errors)


def test_invalid_currency(validator, valid_payment_row):
    row = valid_payment_row.copy()
    row["currency"] = "XYZ"

    result = validator.validate_batch([row])
    assert result.is_valid is False
    assert result.errors[0].error_code == "UNSUPPORTED_CURRENCY"


def test_date_parsing(validator, valid_payment_row):
    # Valid DD/MM/YYYY
    row1 = valid_payment_row.copy()
    row1["payment_id"] = "PAY-DATE-1"
    row1["payment_date"] = "15/03/2024"
    assert validator.validate_batch([row1]).is_valid is True

    # Bad format
    row2 = valid_payment_row.copy()
    row2["payment_id"] = "PAY-DATE-2"
    row2["payment_date"] = "invalid-date"
    res2 = validator.validate_batch([row2])
    assert res2.is_valid is False
    assert res2.errors[0].error_code == "INVALID_DATE_FORMAT"


def test_invalid_payment_method_and_status(validator, valid_payment_row):
    row = valid_payment_row.copy()
    row["payment_method"] = "crypto"
    row["payment_status"] = "unknown_status"

    result = validator.validate_batch([row])
    assert result.is_valid is False
    error_codes = {e.error_code for e in result.errors}
    assert "INVALID_PAYMENT_METHOD" in error_codes
    assert "INVALID_PAYMENT_STATUS" in error_codes


def test_conditional_ifsc_rule(validator, valid_payment_row):
    """P-8: If payment_method is bank transfer, IFSC Code is required and must follow pattern."""
    # Bank transfer with valid IFSC
    row_bt_valid = valid_payment_row.copy()
    row_bt_valid["payment_id"] = "PAY-BT-1"
    row_bt_valid["payment_method"] = "bank transfer"
    row_bt_valid["ifsc_code"] = "UTIB0006666"
    assert validator.validate_batch([row_bt_valid]).is_valid is True

    # Bank transfer missing IFSC
    row_bt_missing = valid_payment_row.copy()
    row_bt_missing["payment_id"] = "PAY-BT-2"
    row_bt_missing["payment_method"] = "bank transfer"
    row_bt_missing["ifsc_code"] = None
    res_missing = validator.validate_batch([row_bt_missing])
    assert res_missing.is_valid is False
    assert res_missing.errors[0].error_code == "MISSING_IFSC_FOR_BANK_TRANSFER"

    # Bank transfer with malformed IFSC
    row_bt_bad = valid_payment_row.copy()
    row_bt_bad["payment_id"] = "PAY-BT-3"
    row_bt_bad["payment_method"] = "bank transfer"
    row_bt_bad["ifsc_code"] = "INVALID123"
    res_bad = validator.validate_batch([row_bt_bad])
    assert res_bad.is_valid is False
    assert res_bad.errors[0].error_code == "MALFORMED_IFSC_CODE"


def test_account_whitelist_check(valid_payment_row):
    validator_with_whitelist = PaymentsValidator(account_whitelist={"2657832927", "999999999"})

    # Known account
    assert validator_with_whitelist.validate_batch([valid_payment_row]).is_valid is True

    # Unknown account
    unknown_row = valid_payment_row.copy()
    unknown_row["account_number"] = "111111111"
    res = validator_with_whitelist.validate_batch([unknown_row])
    assert res.is_valid is False
    assert res.errors[0].error_code == "ACCOUNT_NOT_FOUND"


def test_mixed_batch(validator, valid_payment_row):
    good_row = valid_payment_row.copy()
    good_row["payment_id"] = "PAY-GOOD"

    bad_row = valid_payment_row.copy()
    bad_row["payment_id"] = "PAY-BAD"
    bad_row["amount"] = -10.0

    result = validator.validate_batch([good_row, bad_row])
    assert result.total_records == 2
    assert result.valid_records_count == 1
    assert result.invalid_records_count == 1