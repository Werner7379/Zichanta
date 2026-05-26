"""对比官方 CSV 与 DB 中 2025 股票卖单差异。"""
import asyncio
import csv
import sys
from decimal import Decimal
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from sqlalchemy import select

from app.database import AsyncSessionLocal
from app.models import PortfolioTransaction, TransactionType

CSV = BACKEND.parent / "rechnung" / "Transaction export.csv"


async def main() -> None:
    rows = list(csv.DictReader(CSV.open(encoding="utf-8-sig")))
    csv_sells = []
    for r in rows:
        if (
            r["category"] == "TRADING"
            and r["type"] == "SELL"
            and r["date"][:4] == "2025"
            and (r.get("asset_class") or "").upper() == "STOCK"
        ):
            csv_sells.append(
                (r["date"][:10], r["symbol"], Decimal(r["shares"]), abs(Decimal(r["amount"])))
            )

    async with AsyncSessionLocal() as db:
        r = await db.execute(
            select(PortfolioTransaction).where(
                PortfolioTransaction.source == "trade_republic",
                PortfolioTransaction.transaction_type == TransactionType.SELL,
            )
        )
        db_sells = [
            (t.executed_at.date().isoformat(), t.symbol, t.quantity, t.total_amount)
            for t in r.scalars().all()
            if t.executed_at.year == 2025
        ]

    def key(item):
        d, sym, qty, amt = item
        return (d, sym, qty.quantize(Decimal("0.000001")))

    csv_set = {key(x) for x in csv_sells}
    db_set = {key(x) for x in db_sells}

    missing = csv_set - db_set
    extra = db_set - csv_set

    print(f"CSV 2025 STOCK 卖单: {len(csv_sells)}")
    print(f"DB  2025 卖单:       {len(db_sells)}")
    print(f"CSV 有、DB 缺:       {len(missing)}")
    for m in sorted(missing):
        print(f"  MISSING {m}")
    print(f"DB 有、CSV 无:       {len(extra)}")
    for e in sorted(extra):
        print(f"  EXTRA   {e}")


if __name__ == "__main__":
    asyncio.run(main())
