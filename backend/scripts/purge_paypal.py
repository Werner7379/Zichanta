"""清除 PayPal 相关数据。"""

import asyncio

from sqlalchemy import delete, select

from app.database import AsyncSessionLocal
from app.models import (
    AssetSource,
    BalanceHistoryPoint,
    NormalizedAsset,
    PortfolioTransaction,
    SourceSyncStatus,
)
from app.services.net_worth_service import NetWorthService


async def purge_paypal() -> dict:
    async with AsyncSessionLocal() as db:
        tx_result = await db.execute(
            delete(PortfolioTransaction).where(
                PortfolioTransaction.source == AssetSource.PAYPAL
            )
        )
        asset_result = await db.execute(
            delete(NormalizedAsset).where(NormalizedAsset.source == AssetSource.PAYPAL)
        )
        balance_result = await db.execute(
            delete(BalanceHistoryPoint).where(
                BalanceHistoryPoint.source == AssetSource.PAYPAL
            )
        )

        status = (
            await db.execute(
                select(SourceSyncStatus).where(SourceSyncStatus.source == AssetSource.PAYPAL)
            )
        ).scalar_one_or_none()
        if status:
            status.status = "idle"
            status.error_message = None

        await NetWorthService(db).create_snapshot()
        await db.commit()

        return {
            "transactions_deleted": tx_result.rowcount,
            "assets_deleted": asset_result.rowcount,
            "balance_points_deleted": balance_result.rowcount,
        }


if __name__ == "__main__":
    stats = asyncio.run(purge_paypal())
    print("PayPal 数据已清除:", stats)
