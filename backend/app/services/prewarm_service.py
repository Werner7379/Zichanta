"""TR 域缓存预热服务。"""

from __future__ import annotations

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AssetSource
from app.services.materialized_analytics_service import MaterializedAnalyticsService
from app.services.portfolio_analytics_service import PortfolioAnalyticsService
from app.services.tr_dashboard_service import TrDashboardService

logger = logging.getLogger(__name__)


class PrewarmService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def warm_tr_domain(self) -> None:
        """预热 TR 常用接口缓存。"""
        analytics = PortfolioAnalyticsService(self.db)
        mat = MaterializedAnalyticsService(self.db)
        dashboard = TrDashboardService(self.db)
        try:
            overview = await analytics.get_portfolio_overview()
            await mat.set("overview::", overview)
            companies = await analytics.get_companies_summary(AssetSource.TRADE_REPUBLIC)
            await mat.set("companies::", companies)
            timing = await analytics.get_timing_review(AssetSource.TRADE_REPUBLIC, limit=5)
            await mat.set("timing:5", timing)
            # 看板本身会触发行情缓存预热
            await dashboard.get_dashboard(history_days=30)
        except Exception as exc:
            logger.warning("TR 预热失败: %s", exc)
