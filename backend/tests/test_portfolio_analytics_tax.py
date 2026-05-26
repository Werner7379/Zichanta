"""TR 盈亏税费拆分测试。"""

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
        self.executed_at = kwargs.get("executed_at")


def test_split_capital_tax():
    capital, solidarity = PortfolioAnalyticsService._split_capital_tax(Decimal("26.38"))
    assert capital == Decimal("25.00")
    assert solidarity == Decimal("1.38")


def test_sell_applies_withheld_tax():
    svc = PortfolioAnalyticsService(db=None)  # type: ignore[arg-type]
    state = _LedgerState()
    tx = _FakeTx(
        transaction_type=TransactionType.SELL,
        quantity=Decimal("10"),
        total_amount=Decimal("200"),
        fees=Decimal("1"),
        taxes=Decimal("26.38"),
    )
    state.quantity = Decimal("10")
    state.total_cost = Decimal("150")

    pnl = svc._apply_transaction(state, tx)

    assert pnl == Decimal("49.00")
    assert state.total_taxes_withheld == Decimal("26.38")
    assert state.total_capital_gains_tax == Decimal("25.00")
    assert state.total_solidarity_tax == Decimal("1.38")


def test_attach_pnl_pcts_closed_position():
    row: dict = {}
    PortfolioAnalyticsService._attach_pnl_pcts(
        row,
        cost_basis=Decimal("0"),
        unrealized=Decimal("0"),
        total_invested=Decimal("1000"),
        realized_pnl=Decimal("200"),
        realized_after_tax=Decimal("150"),
        quantity_held=Decimal("0"),
    )
    assert row["total_return_pct"] == Decimal("20.00")
    assert row["total_return_gain_pct"] == Decimal("20.00")
    assert row["total_return_loss_pct"] is None
    assert row["total_return_after_tax_pct"] == Decimal("15.00")
    assert row["realized_pnl_pct"] == Decimal("20.00")


def test_attach_pnl_pcts_open_position():
    row: dict = {}
    PortfolioAnalyticsService._attach_pnl_pcts(
        row,
        cost_basis=Decimal("500"),
        unrealized=Decimal("50"),
        net_after_tax=Decimal("520"),
        total_invested=Decimal("1000"),
        realized_pnl=Decimal("100"),
        realized_after_tax=Decimal("80"),
        quantity_held=Decimal("10"),
    )
    assert row["unrealized_pnl_pct"] == Decimal("10.00")
    assert row["total_return_pct"] == Decimal("15.00")
    assert row["total_return_gain_pct"] == Decimal("15.00")
    assert row["total_return_after_tax_pct"] == Decimal("13.00")


def test_tax_refund_increases_after_tax_total():
    svc = PortfolioAnalyticsService(db=None)  # type: ignore[arg-type]
    state = _LedgerState(realized_pnl=Decimal("100"), total_taxes_withheld=Decimal("26.38"))
    tx = _FakeTx(
        transaction_type=TransactionType.TAX_REFUND,
        total_amount=Decimal("5.00"),
    )

    refund = svc._apply_transaction(state, tx)

    assert refund == Decimal("5.00")
    assert state.total_tax_refunds == Decimal("5.00")
    assert state.realized_pnl == Decimal("100")
