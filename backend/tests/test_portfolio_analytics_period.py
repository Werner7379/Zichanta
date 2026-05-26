"""时段筛选盈亏统计测试。"""

from datetime import datetime, timezone
from decimal import Decimal

from app.models import TransactionType
from app.services.portfolio_analytics_service import PortfolioAnalyticsService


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
            "executed_at", datetime(2025, 6, 1, tzinfo=timezone.utc)
        )


def test_period_sell_uses_pre_period_cost_basis():
    svc = PortfolioAnalyticsService(db=None)  # type: ignore[arg-type]
    sym = "US1234567890"
    txs = [
        _FakeTx(
            id=1,
            symbol=sym,
            transaction_type=TransactionType.BUY,
            quantity=Decimal("10"),
            total_amount=Decimal("100"),
            fees=Decimal("1"),
            executed_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
        ),
        _FakeTx(
            id=2,
            symbol=sym,
            transaction_type=TransactionType.SELL,
            quantity=Decimal("10"),
            total_amount=Decimal("80"),
            fees=Decimal("1"),
            taxes=Decimal("5"),
            executed_at=datetime(2025, 6, 1, tzinfo=timezone.utc),
        ),
    ]
    period_map = svc._compute_period_ledger_metrics(
        txs,
        start_date=datetime(2025, 1, 1, tzinfo=timezone.utc),
        end_date=datetime(2025, 12, 31, tzinfo=timezone.utc),
    )
    assert sym in period_map
    # proceeds 79 - cost 101 = -22
    assert period_map[sym]["realized_pnl"] == Decimal("-22.00")
    assert period_map[sym]["realized_pnl_after_tax"] == Decimal("-27.00")


def test_period_excludes_dividends_from_realized():
    svc = PortfolioAnalyticsService(db=None)  # type: ignore[arg-type]
    sym = "US1234567890"
    txs = [
        _FakeTx(
            id=1,
            symbol=sym,
            transaction_type=TransactionType.BUY,
            quantity=Decimal("10"),
            total_amount=Decimal("100"),
            fees=Decimal("1"),
            executed_at=datetime(2025, 1, 2, tzinfo=timezone.utc),
        ),
        _FakeTx(
            id=2,
            symbol=sym,
            transaction_type=TransactionType.DIVIDEND,
            quantity=Decimal("0"),
            total_amount=Decimal("50"),
            taxes=Decimal("10"),
            executed_at=datetime(2025, 3, 1, tzinfo=timezone.utc),
        ),
        _FakeTx(
            id=3,
            symbol=sym,
            transaction_type=TransactionType.SELL,
            quantity=Decimal("10"),
            total_amount=Decimal("120"),
            fees=Decimal("1"),
            taxes=Decimal("5"),
            executed_at=datetime(2025, 6, 1, tzinfo=timezone.utc),
        ),
    ]
    period_map = svc._compute_period_ledger_metrics(
        txs,
        start_date=datetime(2025, 1, 1, tzinfo=timezone.utc),
        end_date=datetime(2025, 12, 31, tzinfo=timezone.utc),
    )
    pm = period_map[sym]
    # sell pnl 119-101=18, after tax 18-5=13 — dividend 50 must not be included
    assert pm["realized_pnl"] == Decimal("18.00")
    assert pm["realized_pnl_after_tax"] == Decimal("13.00")


def test_period_excludes_closed_positions_without_activity():
    svc = PortfolioAnalyticsService(db=None)  # type: ignore[arg-type]
    sym = "US1234567890"
    txs = [
        _FakeTx(
            id=1,
            symbol=sym,
            transaction_type=TransactionType.BUY,
            quantity=Decimal("10"),
            total_amount=Decimal("100"),
            fees=Decimal("1"),
            executed_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
        ),
        _FakeTx(
            id=2,
            symbol=sym,
            transaction_type=TransactionType.SELL,
            quantity=Decimal("10"),
            total_amount=Decimal("150"),
            fees=Decimal("1"),
            taxes=Decimal("10"),
            executed_at=datetime(2024, 6, 1, tzinfo=timezone.utc),
        ),
    ]
    period_map = svc._compute_period_ledger_metrics(
        txs,
        start_date=datetime(2025, 1, 1, tzinfo=timezone.utc),
        end_date=datetime(2025, 12, 31, tzinfo=timezone.utc),
    )
    assert sym not in period_map
