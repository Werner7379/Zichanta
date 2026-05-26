"""卖飞榜 / 逃顶榜逻辑测试。"""

from datetime import datetime, timezone
from decimal import Decimal

from app.models import TransactionType
from app.services.portfolio_analytics_service import PortfolioAnalyticsService, _LedgerState


class _FakeTx:
    def __init__(self, **kwargs):
        self.id = kwargs.get("id", 1)
        self.symbol = kwargs.get("symbol", "US1234567890")
        self.name = kwargs.get("name", "Test Co")
        self.transaction_type = kwargs["transaction_type"]
        self.quantity = kwargs.get("quantity", Decimal("0"))
        self.price = kwargs.get("price", Decimal("0"))
        self.total_amount = kwargs["total_amount"]
        self.currency = kwargs.get("currency", "EUR")
        self.fees = kwargs.get("fees", Decimal("0"))
        self.taxes = kwargs.get("taxes", Decimal("0"))
        self.executed_at = kwargs.get(
            "executed_at", datetime(2026, 1, 1, tzinfo=timezone.utc)
        )


def test_sell_unit_price_from_amount():
    tx = _FakeTx(
        transaction_type=TransactionType.SELL,
        quantity=Decimal("10"),
        price=Decimal("0"),
        total_amount=Decimal("100"),
    )
    assert PortfolioAnalyticsService._sell_unit_price(tx) == Decimal("10.0000")


def test_loss_sell_pnl_negative():
    svc = PortfolioAnalyticsService(db=None)  # type: ignore[arg-type]
    state = _LedgerState()
    buy = _FakeTx(
        id=1,
        transaction_type=TransactionType.BUY,
        quantity=Decimal("10"),
        total_amount=Decimal("200"),
        fees=Decimal("1"),
    )
    sell = _FakeTx(
        id=2,
        transaction_type=TransactionType.SELL,
        quantity=Decimal("10"),
        total_amount=Decimal("150"),
        fees=Decimal("1"),
    )
    svc._apply_transaction(state, buy)
    pnl = svc._apply_transaction(state, sell)
    assert pnl == Decimal("-52.00")


def test_infer_asset_class_faktor_is_derivative():
    cls = PortfolioAnalyticsService._infer_asset_class(
        "Long Faktor Optionsschein 10", None
    )
    assert cls == "DERIVATIVE"


def test_is_common_stock_only_stock():
    assert PortfolioAnalyticsService._is_common_stock("STOCK") is True
    assert PortfolioAnalyticsService._is_common_stock("stock") is True
    assert PortfolioAnalyticsService._is_common_stock("DERIVATIVE") is False
    assert PortfolioAnalyticsService._is_common_stock("FUND") is False
