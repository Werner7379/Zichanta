"""德银交易去重测试。"""

from datetime import datetime, timezone
from decimal import Decimal

from app.models import TransactionType
from app.services.deutsche_bank_service import DeutscheBankService


def test_stable_external_id_ignores_iban():
    dt = datetime(2026, 5, 18, tzinfo=timezone.utc)
    id1 = DeutscheBankService._build_external_id("", dt, Decimal("-48.95"), "Amazon Shop", "")
    id2 = DeutscheBankService._build_external_id("DE89370400440532013000", dt, Decimal("-48.95"), "Amazon Shop", "")
    assert id1 == id2


def test_stable_external_id_normalizes_whitespace():
    dt = datetime(2026, 5, 18, tzinfo=timezone.utc)
    id1 = DeutscheBankService._build_external_id("", dt, Decimal("-48.95"), "Amazon  Shop", "")
    id2 = DeutscheBankService._build_external_id("", dt, Decimal("-48.95"), "amazon shop", "")
    assert id1 == id2


def test_names_match_prefix():
    assert DeutscheBankService._names_match(
        "Amazon Shop — Rechnung 123",
        "Amazon Shop — Rechnung 123 — extra line from second import",
    )


def test_legacy_and_stable_ids_differ():
    dt = datetime(2026, 5, 18, 10, 30, tzinfo=timezone.utc)
    stable = DeutscheBankService._build_external_id("", dt, Decimal("-1.00"), "Test", "")
    legacy = DeutscheBankService._legacy_external_id("DE123", dt, Decimal("-1.00"), "Test", "Counter")
    assert stable != legacy


def test_signed_amount_direction_for_external_id():
    dt = datetime(2026, 5, 18, tzinfo=timezone.utc)
    dep = DeutscheBankService._stable_external_id(
        dt, TransactionType.DEPOSIT, Decimal("100.00"), "Salary", ""
    )
    wd = DeutscheBankService._stable_external_id(
        dt, TransactionType.WITHDRAWAL, Decimal("-100.00"), "Salary", ""
    )
    assert dep != wd
