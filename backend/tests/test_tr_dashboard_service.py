"""看板盈亏率逻辑测试。"""

from decimal import Decimal

from app.services.tr_dashboard_service import TrDashboardService


def test_holding_position_pnl_vs_intraday():
    svc = TrDashboardService(db=None)  # type: ignore[arg-type]
    quote = {
        "last_price": Decimal("10"),
        "change_pct": Decimal("5"),
        "change_amount": Decimal("0.5"),
    }

    import asyncio

    async def run() -> None:
        holding = await svc._build_instrument(
            symbol="DE000TEST0001",
            name="Test",
            source="holding",
            quote=quote,
            quantity=Decimal("100"),
            avg_cost=Decimal("8"),
            pnl_mode="position",
        )
        assert holding["change_pct"] == Decimal("25.00")
        assert holding["change_amount"] == Decimal("2.00")

        watch = await svc._build_instrument(
            symbol="AAPL",
            name="Apple",
            source="watchlist",
            quote=quote,
            pnl_mode="intraday",
        )
        assert watch["change_pct"] == Decimal("5")
        assert watch["change_amount"] == Decimal("0.5")

    asyncio.run(run())
