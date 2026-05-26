"""Steuerkorrektur / TAX_OPTIMIZATION 解析与盈亏过滤测试。"""

from datetime import datetime, timezone
from decimal import Decimal

from pytr.event import Event, PPEventType

from app.models import TransactionType
from app.services.portfolio_analytics_service import PortfolioAnalyticsService
from app.services.portfolio_service import PortfolioService
from app.services.tr_pytr_service import TradeRepublicPytrService


class _FakeTx:
    def __init__(self, **kwargs):
        self.symbol = kwargs.get("symbol", "")
        self.name = kwargs.get("name", "")
        self.transaction_type = kwargs["transaction_type"]


def test_pytr_buy_isin_from_note_when_isin_column_empty():
    svc = PortfolioService(db=None)  # type: ignore[arg-type]
    row = {
        "date": "2025-03-10T14:22:00",
        "type": "Buy",
        "value": "150.00",
        "note": "Long Faktor Optionsschein 10 - DE000HT96BL3",
        "isin": "",
        "shares": "100",
        "fees": "1.00",
        "taxes": "",
    }
    parsed = svc._parse_transaction_row(row)
    assert parsed is not None
    assert parsed["transaction_type"] == TransactionType.BUY
    assert parsed["symbol"] == "DE000HT96BL3"
    assert parsed["quantity"] == Decimal("100")


def test_resolve_symbol_from_pytr_row_prefers_isin2():
    row = {"isin": "", "isin2": "DE000HT96BL3", "note": "Other"}
    assert PortfolioService._resolve_symbol_from_pytr_row(row) == "DE000HT96BL3"


def test_pytr_tax_refund_isin_from_note():
    svc = PortfolioService(db=None)  # type: ignore[arg-type]
    row = {
        "date": "2025-06-06T10:00:00",
        "type": "Tax refund",
        "value": "12.50",
        "note": "Meta Platforms (A) - US30303M1027",
        "isin": "",
        "shares": "",
        "fees": "",
        "taxes": "",
    }
    parsed = svc._parse_transaction_row(row)
    assert parsed is not None
    assert parsed["transaction_type"] == TransactionType.TAX_REFUND
    assert parsed["symbol"] == "US30303M1027"
    assert parsed["total_amount"] == Decimal("12.50")


def test_official_csv_tax_optimization_isin_from_description():
    svc = PortfolioService(db=None)  # type: ignore[arg-type]
    row = {
        "datetime": "2025-10-22T22:34:34.699724Z",
        "category": "CASH",
        "type": "TAX_OPTIMIZATION",
        "tax": "933.93",
        "amount": "0",
        "currency": "EUR",
        "description": "NVIDIA Corp - US67066G1040 Steuerkorrektur",
        "transaction_id": "22a6d193-fb4f-4305-8d82-6e4c92c2c744",
    }
    parsed = svc._parse_transaction_row(row)
    assert parsed is not None
    assert parsed["transaction_type"] == TransactionType.TAX_REFUND
    assert parsed["symbol"] == "US67066G1040"
    assert parsed["total_amount"] == Decimal("933.93")


def test_is_tradable_tax_refund_requires_isin():
    with_isin = _FakeTx(
        symbol="US67066G1040",
        transaction_type=TransactionType.TAX_REFUND,
    )
    without_isin = _FakeTx(
        symbol="TAXOPT",
        transaction_type=TransactionType.TAX_REFUND,
    )
    empty_isin = _FakeTx(
        symbol="",
        transaction_type=TransactionType.TAX_REFUND,
    )

    assert PortfolioAnalyticsService._is_tradable(with_isin) is True
    assert PortfolioAnalyticsService._is_tradable(without_isin) is False
    assert PortfolioAnalyticsService._is_tradable(empty_isin) is False


def test_enrich_trade_events_sets_isin_from_raw():
    raw = {
        "timestamp": "2025-03-10T14:22:00+00:00",
        "title": "Kauforder",
        "subtitle": "Long Faktor Optionsschein 10",
        "icon": "logos/DE000HT96BL3/v2",
        "eventType": "trading_trade_executed",
        "amount": {"value": -150.0, "currency": "EUR"},
        "details": {
            "sections": [
                {
                    "type": "header",
                    "data": {"icon": "logos/DE000HT96BL3/v2"},
                }
            ]
        },
    }
    event = Event(
        PPEventType.BUY,
        datetime(2025, 3, 10, 14, 22, tzinfo=timezone.utc),
        "Kauforder",
        None,
        None,
        Decimal("100"),
        None,
        Decimal("150"),
        Decimal("1"),
        None,
        "Long Faktor Optionsschein 10",
    )

    TradeRepublicPytrService._enrich_trade_events([raw], [event])

    assert event.isin == "DE000HT96BL3"


def test_enrich_tax_refund_events_sets_isin_from_raw():
    raw = {
        "timestamp": "2025-06-06T10:00:00+00:00",
        "title": "Steuerkorrektur",
        "subtitle": "Meta Platforms (A)",
        "icon": "logos/US30303M1027/v2",
        "eventType": "TAX_CORRECTION",
        "amount": {"value": 12.5, "currency": "EUR"},
        "details": {
            "sections": [
                {
                    "type": "header",
                    "data": {"icon": "logos/US30303M1027/v2"},
                }
            ]
        },
    }
    event = Event(
        PPEventType.TAX_REFUND,
        datetime(2025, 6, 6, 10, 0, tzinfo=timezone.utc),
        "Steuerkorrektur",
        None,
        None,
        None,
        None,
        12.5,
        None,
        None,
        None,
    )

    TradeRepublicPytrService._enrich_tax_refund_events([raw], [event])

    assert event.isin == "US30303M1027"
    assert event.note == "Meta Platforms (A)"


def test_official_csv_tax_optimization_links_to_recent_sell():
    svc = PortfolioService(db=None)  # type: ignore[arg-type]
    sell = {
        "datetime": "2026-05-22T18:26:32.531Z",
        "category": "TRADING",
        "type": "SELL",
        "symbol": "US67066G1040",
        "name": "NVIDIA",
        "shares": "-28",
        "price": "187.52",
        "amount": "5250.56",
        "currency": "EUR",
        "transaction_id": "sell-nvda",
    }
    refund = {
        "datetime": "2026-05-23T08:10:40.844130Z",
        "category": "CASH",
        "type": "TAX_OPTIMIZATION",
        "tax": "454.80",
        "currency": "EUR",
        "description": "Tax Optimisation",
        "transaction_id": "refund-nvda",
    }
    parsed = [svc._parse_transaction_row(sell), svc._parse_transaction_row(refund)]
    PortfolioService._link_tax_refunds_to_sells([p for p in parsed if p])
    linked = parsed[1]
    assert linked is not None
    assert linked["symbol"] == "US67066G1040"
    assert linked["total_amount"] == Decimal("454.80")


def test_official_csv_tax_optimization_without_sell_stays_unlinked():
    svc = PortfolioService(db=None)  # type: ignore[arg-type]
    row = {
        "datetime": "2025-10-22T22:34:34.699724Z",
        "category": "CASH",
        "type": "TAX_OPTIMIZATION",
        "tax": "933.93",
        "currency": "EUR",
        "description": "Tax Optimisation",
        "transaction_id": "22a6d193-fb4f-4305-8d82-6e4c92c2c744",
    }
    parsed = svc._parse_transaction_row(row)
    assert parsed is not None
    assert parsed["symbol"] == ""
    PortfolioService._link_tax_refunds_to_sells([parsed])
    assert parsed["symbol"] == ""
