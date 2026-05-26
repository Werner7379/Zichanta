"""PayPal 交易解析测试。"""

from datetime import datetime, timezone
from decimal import Decimal

from app.integrations.paypal import PayPalIntegration
from app.models import TransactionType


def test_parse_paypal_deposit():
    item = {
        "transaction_info": {
            "transaction_id": "03A84379GE3808324",
            "transaction_status": "S",
            "transaction_initiation_date": "2022-05-02T07:24:52Z",
            "transaction_amount": {"currency_code": "EUR", "value": "105.00"},
            "fee_amount": {"currency_code": "EUR", "value": "-0.40"},
            "transaction_subject": "Shop payment",
        },
        "payer_info": {
            "payer_name": {"alternate_full_name": "John Doe"},
        },
    }
    parsed = PayPalIntegration._parse_transaction(item)
    assert parsed is not None
    assert parsed["external_id"] == "03A84379GE3808324"
    assert parsed["transaction_type"] == TransactionType.DEPOSIT
    assert parsed["total_amount"] == Decimal("104.60")
    assert parsed["currency"] == "EUR"
    assert parsed["fees"] == Decimal("0.40")


def test_parse_paypal_withdrawal():
    item = {
        "transaction_info": {
            "transaction_id": "WITHDRAW123456789",
            "transaction_status": "S",
            "transaction_initiation_date": "2023-01-15T12:00:00Z",
            "transaction_amount": {"currency_code": "EUR", "value": "-50.00"},
            "fee_amount": {"currency_code": "EUR", "value": "-1.00"},
            "transaction_subject": "Payment sent",
        },
    }
    parsed = PayPalIntegration._parse_transaction(item)
    assert parsed is not None
    assert parsed["transaction_type"] == TransactionType.WITHDRAWAL
    assert parsed["total_amount"] == Decimal("51.00")


def test_parse_paypal_skip_pending():
    item = {
        "transaction_info": {
            "transaction_id": "PENDING1234567890",
            "transaction_status": "P",
            "transaction_amount": {"currency_code": "EUR", "value": "10.00"},
        },
    }
    assert PayPalIntegration._parse_transaction(item) is None


def test_parse_paypal_datetime():
    dt = PayPalIntegration._parse_paypal_datetime("2022-05-02T07:24:52Z")
    assert dt == datetime(2022, 5, 2, 7, 24, 52, tzinfo=timezone.utc)
