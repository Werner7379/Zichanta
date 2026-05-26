"""统一同步调度服务 — 协调各数据源同步与快照生成。"""

import logging
from typing import List

from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.deutsche_bank_manual import DeutscheBankManualIntegration
from app.integrations.finapi_deutsche_bank import FinAPIDeutscheBankIntegration
from app.integrations.manual_sources import CustomCategoriesIntegration
from app.integrations.paypal import PayPalIntegration
from app.integrations.psd2_deutsche_bank import DeutscheBankPSD2Integration
from app.integrations.trade_republic import TradeRepublicIntegration
from app.config import get_settings
from app.models import AssetSource
from app.schemas import SyncResult
from app.services.fx_service import FxService
from app.services.net_worth_service import NetWorthService
from app.services.settings_service import EffectiveSettings
from app.services.tr_pytr_service import TradeRepublicAuthError
from app.services.materialized_analytics_service import MaterializedAnalyticsService

logger = logging.getLogger(__name__)


class SyncService:
    """数据源同步编排服务。"""

    def __init__(self, db: AsyncSession):
        self.db = db
        self.net_worth = NetWorthService(db)
        self.fx = FxService(db)

    async def sync_source(self, source: AssetSource) -> SyncResult:
        """同步单个数据源。"""
        try:
            if source == AssetSource.DEUTSCHE_BANK:
                effective = await EffectiveSettings.load(self.db)
                if effective.finapi_configured:
                    integration = FinAPIDeutscheBankIntegration(self.db)
                elif get_settings().psd2_db_configured:
                    integration = DeutscheBankPSD2Integration(self.db)
                else:
                    integration = DeutscheBankManualIntegration(self.db)
            elif source == AssetSource.PAYPAL:
                integration = PayPalIntegration(self.db)
            elif source == AssetSource.TRADE_REPUBLIC:
                integration = TradeRepublicIntegration(self.db)
            elif source == AssetSource.CUSTOM:
                integration = CustomCategoriesIntegration(self.db)
            else:
                return SyncResult(
                    source=source,
                    success=False,
                    message=f"未知数据源: {source.value}",
                )

            if not await integration.is_configured():
                return SyncResult(
                    source=source,
                    success=False,
                    message=f"{source.value} 未配置或无可用数据",
                )

            count = await integration.sync()
            await self.net_worth.update_sync_status(source, success=True)
            if source in (
                AssetSource.DEUTSCHE_BANK,
                AssetSource.TRADE_REPUBLIC,
                AssetSource.PAYPAL,
                AssetSource.CUSTOM,
            ):
                await self.net_worth.create_snapshot()
            if source == AssetSource.TRADE_REPUBLIC:
                await MaterializedAnalyticsService(self.db).bump_version()
            message = "同步成功"
            if source == AssetSource.TRADE_REPUBLIC:
                message = "同步成功（持仓已更新；交易历史请导入官方 CSV）"
                tx_count = getattr(integration, "last_transactions_imported", 0)
                if tx_count > 0:
                    message = f"同步成功（pytr 导入 {tx_count} 条交易）"
            if source == AssetSource.PAYPAL:
                effective = await EffectiveSettings.load(self.db)
                s = effective
                tx_count = getattr(integration, "last_transactions_synced", 0)
                if s.paypal_mode == "sandbox" and not s.paypal_sync_sandbox and count == 0:
                    if tx_count > 0:
                        message = f"同步成功（沙盒余额已跳过，新增 {tx_count} 条交易）"
                    else:
                        message = "同步成功（沙盒 PayPal 已跳过，非真实余额）"
                elif tx_count > 0:
                    message = f"同步成功（新增 {tx_count} 条交易）"
            return SyncResult(
                source=source,
                success=True,
                message=message,
                assets_synced=count,
            )
        except TradeRepublicAuthError as e:
            logger.exception("同步 %s 失败", source.value)
            await self.net_worth.update_sync_status(source, success=False, error_message=str(e))
            return SyncResult(source=source, success=False, message=str(e))
        except Exception as e:
            logger.exception("同步 %s 失败", source.value)
            await self.net_worth.update_sync_status(source, success=False, error_message=str(e))
            return SyncResult(
                source=source,
                success=False,
                message=str(e),
            )

    async def sync_all(self) -> List[SyncResult]:
        """同步所有已配置的数据源并创建快照。"""
        await self.fx.refresh_rates()

        results: List[SyncResult] = []
        sources = [
            AssetSource.DEUTSCHE_BANK,
            AssetSource.TRADE_REPUBLIC,
            AssetSource.PAYPAL,
            AssetSource.CUSTOM,
        ]

        for source in sources:
            result = await self.sync_source(source)
            results.append(result)

        await self.net_worth.create_snapshot()
        return results
