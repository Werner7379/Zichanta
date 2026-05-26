"""数据源集成基类。"""

from abc import ABC, abstractmethod
from typing import List

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AssetSource


class BaseIntegration(ABC):
    """所有数据源集成的抽象基类。"""

    source: AssetSource

    def __init__(self, db: AsyncSession):
        self.db = db

    @abstractmethod
    async def is_configured(self) -> bool:
        """检查集成是否已配置。"""

    @abstractmethod
    async def fetch_assets(self) -> List[dict]:
        """拉取并返回归一化资产字典列表。"""

    @abstractmethod
    async def sync(self) -> int:
        """执行同步，返回同步的资产数量。"""
