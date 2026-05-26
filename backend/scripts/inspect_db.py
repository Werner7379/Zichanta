"""Inspect normalized assets and snapshots."""
import asyncio
from sqlalchemy import select, text
from app.database import AsyncSessionLocal
from app.models import NormalizedAsset, AssetSource, NetWorthSnapshot, PortfolioTransaction


async def main() -> None:
    async with AsyncSessionLocal() as db:
        for src in (AssetSource.TRADE_REPUBLIC, AssetSource.PAYPAL):
            stmt = select(NormalizedAsset).where(NormalizedAsset.source == src)
            rows = (await db.execute(stmt)).scalars().all()
            print(f"\n=== {src.value} ({len(rows)} rows) ===")
            for r in rows:
                print(f"  id={r.id} symbol={r.symbol!r} name={r.name[:60]!r} value={r.value} {r.currency}")

        tx_count = (await db.execute(select(PortfolioTransaction))).scalars().all()
        print(f"\n=== portfolio_transactions: {len(tx_count)} ===")

        snaps = (await db.execute(select(NetWorthSnapshot).order_by(NetWorthSnapshot.snapshot_at.desc()).limit(5)))
        print("\n=== recent snapshots ===")
        for s in snaps.scalars().all():
            print(f"  {s.snapshot_at} EUR={s.total_eur} breakdown={s.breakdown_json}")


if __name__ == "__main__":
    asyncio.run(main())
