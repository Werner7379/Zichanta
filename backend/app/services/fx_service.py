"""汇率服务 — 从 ECB 获取汇率并以 EUR 为基准进行换算。"""

import logging
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from io import BytesIO
from typing import Dict, Optional
from xml.etree import ElementTree

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import FxRate

logger = logging.getLogger(__name__)

# ECB XML 命名空间
ECB_NS = {"gesmes": "http://www.gesmes.org/xml/2002-08-01", "eurofxref": "http://www.ecb.int/vocabulary/2002-08-01/eurofxref"}


class FxService:
    """外汇换算引擎。"""

    def __init__(self, db: AsyncSession):
        self.db = db
        self.settings = get_settings()
        self._rates_cache: Optional[Dict[str, Decimal]] = None

    async def fetch_ecb_rates(self) -> Dict[str, Decimal]:
        """从 ECB API 拉取最新 EUR 基准汇率。"""
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(self.settings.ecb_api_url)
            response.raise_for_status()

        root = ElementTree.parse(BytesIO(response.content)).getroot()
        rates: Dict[str, Decimal] = {"EUR": Decimal("1")}

        for cube in root.findall(".//eurofxref:Cube[@currency]", ECB_NS):
            currency = cube.get("currency")
            rate_str = cube.get("rate")
            if currency and rate_str:
                try:
                    rates[currency] = Decimal(rate_str)
                except InvalidOperation:
                    logger.warning("无法解析汇率: %s=%s", currency, rate_str)

        return rates

    async def refresh_rates(self) -> Dict[str, Decimal]:
        """刷新汇率并持久化到数据库。"""
        rates = await self.fetch_ecb_rates()
        now = datetime.now(timezone.utc)

        for currency, rate in rates.items():
            if currency == "EUR":
                continue
            self.db.add(
                FxRate(
                    base_currency="EUR",
                    target_currency=currency,
                    rate=rate,
                    source="ECB",
                    fetched_at=now,
                )
            )

        await self.db.flush()
        self._rates_cache = rates
        return rates

    async def get_rates(self, force_refresh: bool = False) -> Dict[str, Decimal]:
        """获取当前汇率表，优先使用缓存，其次数据库，最后拉取 ECB。"""
        if self._rates_cache and not force_refresh:
            return self._rates_cache

        if not force_refresh:
            stmt = (
                select(FxRate)
                .where(FxRate.base_currency == "EUR")
                .order_by(FxRate.fetched_at.desc())
                .limit(50)
            )
            result = await self.db.execute(stmt)
            db_rates = result.scalars().all()

            if db_rates:
                rates: Dict[str, Decimal] = {"EUR": Decimal("1")}
                seen: set[str] = set()
                for r in db_rates:
                    if r.target_currency not in seen:
                        rates[r.target_currency] = r.rate
                        seen.add(r.target_currency)
                self._rates_cache = rates
                return rates

        return await self.refresh_rates()

    def to_eur(self, amount: Decimal, currency: str, rates: Dict[str, Decimal]) -> Decimal:
        """将任意币种金额转换为 EUR。"""
        currency = currency.upper()
        if currency == "EUR":
            return amount

        rate = rates.get(currency)
        if rate is None or rate == 0:
            raise ValueError(f"缺少 {currency} 对 EUR 的汇率")

        return (amount / rate).quantize(Decimal("0.0001"))

    def from_eur(self, amount_eur: Decimal, target_currency: str, rates: Dict[str, Decimal]) -> Decimal:
        """将 EUR 金额转换为目标币种。"""
        target_currency = target_currency.upper()
        if target_currency == "EUR":
            return amount_eur

        rate = rates.get(target_currency)
        if rate is None:
            raise ValueError(f"缺少 EUR 对 {target_currency} 的汇率")

        return (amount_eur * rate).quantize(Decimal("0.0001"))

    async def convert(self, amount: Decimal, from_currency: str, to_currency: str) -> Decimal:
        """通用币种转换。"""
        rates = await self.get_rates()
        eur_amount = self.to_eur(amount, from_currency, rates)
        return self.from_eur(eur_amount, to_currency, rates)
