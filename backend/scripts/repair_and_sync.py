"""一键修复：清理沙盒 PayPal、同步 TR、刷新快照、输出诊断报告。"""
from __future__ import annotations

import asyncio
import sys

from sqlalchemy import delete, select

from app.config import Settings
from app.database import AsyncSessionLocal
from app.models import AssetSource, NormalizedAsset, PortfolioTransaction
from app.services.net_worth_service import NetWorthService
from app.services.sync_service import SyncService


async def main() -> int:
    settings = Settings()
    from app.__version__ import BUILD_ID

    print("=" * 50)
    print(f"版本: {BUILD_ID}")
    print(f"PayPal: {settings.paypal_mode} / 沙盒同步={settings.paypal_sync_sandbox}")
    print("资产塔 修复与同步")

    async with AsyncSessionLocal() as db:
        # 1. 沙盒 PayPal 清零
        if settings.paypal_mode == "sandbox" and not settings.paypal_sync_sandbox:
            await db.execute(delete(NormalizedAsset).where(NormalizedAsset.source == AssetSource.PAYPAL))
            print("[OK] 已清除 PayPal 沙盒测试余额")

        sync = SyncService(db)

        # 2. 同步 Trade Republic
        tr_result = await sync.sync_source(AssetSource.TRADE_REPUBLIC)
        print(f"[TR] success={tr_result.success} synced={tr_result.assets_synced} msg={tr_result.message}")

        # 3. PayPal 同步（沙盒会跳过）
        pp_result = await sync.sync_source(AssetSource.PAYPAL)
        print(f"[PayPal] success={pp_result.success} synced={pp_result.assets_synced}")

        # 4. 快照
        await NetWorthService(db).create_snapshot()
        await db.commit()

        # 5. 报告
        stmt = select(NormalizedAsset).where(NormalizedAsset.source == AssetSource.TRADE_REPUBLIC)
        tr_assets = (await db.execute(stmt)).scalars().all()
        print(f"\nTrade Republic 资产 ({len(tr_assets)} 条):")
        for a in tr_assets:
            print(f"  {a.symbol or '-':14} {a.name[:55]:55} {a.value} EUR")

        optionsscheins = [a for a in tr_assets if a.symbol and "FE" in (a.symbol or "")]
        print(f"\nOptionsschein 数量: {len([a for a in tr_assets if 'Optionsschein' in a.name])}")

        tx_count = len((await db.execute(select(PortfolioTransaction))).scalars().all())
        hist = await NetWorthService(db).get_history(limit=500)
        summary = await NetWorthService(db).compute_current()
        print(f"\nCSV 交易记录: {tx_count} 条")
        print(f"趋势图数据点: {len(hist)} 个")
        print(f"净资产总计: {summary.total_eur} EUR")
        print(f"TR 明细条数(仪表盘): {len([a for a in summary.assets if a.source == AssetSource.TRADE_REPUBLIC])}")

        if len([a for a in summary.assets if a.source == AssetSource.TRADE_REPUBLIC and 'Optionsschein' in a.name]) < 2:
            print("\n[WARN] 仪表盘 Optionsschein 不足 2 条，请检查 TR 连接或 pytr 拉取")
            return 1

        print("\n[完成] 修复成功")
        return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
