"""CSV 交易历史回放测试。"""

from datetime import datetime, timezone
from decimal import Decimal

from app.models import AssetSource, TransactionType
from app.services.net_worth_service import NetWorthService


class _FakeTx:
    def __init__(self, tx_type, amount, executed_at):
        self.transaction_type = tx_type
        self.total_amount = Decimal(str(amount))
        self.executed_at = executed_at


def test_tx_cash_delta():
    svc = NetWorthService(db=None)  # type: ignore[arg-type]
    dep = _FakeTx(TransactionType.DEPOSIT, "100", datetime.now(timezone.utc))
    wd = _FakeTx(TransactionType.WITHDRAWAL, "40", datetime.now(timezone.utc))
    assert svc._tx_cash_delta(dep) == Decimal("100")
    assert svc._tx_cash_delta(wd) == Decimal("-40")
