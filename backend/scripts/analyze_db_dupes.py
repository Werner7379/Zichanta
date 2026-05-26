"""分析德银交易重复情况。"""
import asyncio

from sqlalchemy import text

from app.database import AsyncSessionLocal


async def main() -> None:
    async with AsyncSessionLocal() as db:
        total = (
            await db.execute(
                text(
                    "SELECT COUNT(*) FROM portfolio_transactions WHERE source='deutsche_bank'"
                )
            )
        ).scalar_one()
        uniq = (
            await db.execute(
                text(
                    """
                    SELECT COUNT(*) FROM (
                        SELECT DISTINCT date(executed_at), total_amount, transaction_type
                        FROM portfolio_transactions WHERE source='deutsche_bank'
                    )
                    """
                )
            )
        ).scalar_one()
        print(f"deutsche_bank total={total} unique(day,amount,type)={uniq} extra={total - uniq}")

        rows = (
            await db.execute(
                text(
                    """
                    SELECT date(executed_at) AS d, total_amount, transaction_type, COUNT(*) AS c
                    FROM portfolio_transactions
                    WHERE source='deutsche_bank'
                    GROUP BY date(executed_at), total_amount, transaction_type
                    HAVING COUNT(*) > 1
                    ORDER BY c DESC
                    LIMIT 20
                    """
                )
            )
        ).fetchall()
        print(f"duplicate groups: {len(rows)}")
        for row in rows[:10]:
            print(" ", row)


if __name__ == "__main__":
    asyncio.run(main())
