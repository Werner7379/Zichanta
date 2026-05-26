"""Trade Republic 集成 — pytr 自动同步持仓与交易历史。"""

import logging
from typing import List

from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.base import BaseIntegration
from app.models import AssetSource
from app.services.asset_service import AssetService
from app.services.portfolio_service import PortfolioService
from app.services.prewarm_service import PrewarmService
from app.services.settings_service import EffectiveSettings
from app.services.tr_pytr_service import TradeRepublicPytrService

logger = logging.getLogger(__name__)


class TradeRepublicIntegration(BaseIntegration):
    """Trade Republic 资产同步（持仓 + timeline 交易历史）。"""

    source = AssetSource.TRADE_REPUBLIC
    last_transactions_imported: int = 0

    def __init__(self, db: AsyncSession):
        super().__init__(db)
        self.asset_service = AssetService(db)
        self.portfolio_service = PortfolioService(db)
        self._effective: EffectiveSettings | None = None
        self.pytr: TradeRepublicPytrService | None = None

    async def _ensure(self) -> EffectiveSettings:
        if self._effective is None:
            self._effective = await EffectiveSettings.load(self.db)
            self.pytr = TradeRepublicPytrService(self._effective)
        return self._effective

    async def is_configured(self) -> bool:
        effective = await self._ensure()
        return effective.tr_configured

    async def fetch_assets(self) -> List[dict]:
        """从 TR API 拉取归一化资产列表。"""
        await self._ensure()
        if not self.pytr or not self.pytr.configured:
            raise RuntimeError(
                "Trade Republic 未配置，请在集成设置中配置手机号与 PIN"
            )
        assets, _ = await self.pytr.fetch_portfolio()
        return assets

    async def sync_holdings(self) -> int:
        """仅同步持仓与现金（快速，供页面刷新）。"""
        return await self.sync(include_transactions=False)

    async def sync(self, include_transactions: bool = False) -> int:
        await self._ensure()
        if not self.pytr or not self.pytr.configured:
            raise RuntimeError(
                "Trade Republic 未配置，请在集成设置中配置手机号与 PIN"
            )

        assets, api_positions = await self.pytr.fetch_portfolio()
        await self.asset_service.replace_source_assets(self.source, assets)
        await self.portfolio_service.upsert_api_positions(api_positions)

        self.last_transactions_imported = 0
        if include_transactions:
            try:
                rows = await self.pytr.fetch_transaction_rows()
                imported, skipped, updated, errors = (
                    await self.portfolio_service.replace_tr_transactions_from_api(rows)
                )
                self.last_transactions_imported = imported + updated
                if errors:
                    logger.warning("TR 交易导入部分失败: %s", errors[:5])
                logger.info(
                    "TR 交易历史 pytr 同步：新增 %d，更新 %d，跳过 %d",
                    imported,
                    updated,
                    skipped,
                )
            except Exception as exc:
                logger.warning("TR 交易历史 pytr 同步失败（持仓已更新）: %s", exc)
        else:
            logger.info("TR 同步仅更新持仓；交易历史请使用官方 CSV 导入")

        await PrewarmService(self.db).warm_tr_domain()
        return len(assets)
