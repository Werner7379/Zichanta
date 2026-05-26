"""分析结果物化缓存（DB + 版本）。"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AppSetting, MaterializedAnalytics

_VERSION_KEY = "tr_analytics_version"


class MaterializedAnalyticsService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def version(self) -> str:
        row = await self.db.get(AppSetting, _VERSION_KEY)
        if row and row.value:
            return row.value
        v = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        self.db.add(AppSetting(key=_VERSION_KEY, value=v))
        await self.db.flush()
        return v

    async def bump_version(self) -> str:
        new_v = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S") + "-" + uuid.uuid4().hex[:6]
        row = await self.db.get(AppSetting, _VERSION_KEY)
        if row:
            row.value = new_v
        else:
            self.db.add(AppSetting(key=_VERSION_KEY, value=new_v))
        await self.db.flush()
        return new_v

    async def get(self, key: str) -> Optional[dict]:
        v = await self.version()
        stmt = select(MaterializedAnalytics).where(
            MaterializedAnalytics.key == key,
            MaterializedAnalytics.version == v,
        )
        row = (await self.db.execute(stmt)).scalar_one_or_none()
        return row.payload if row else None

    async def set(self, key: str, payload: dict) -> None:
        v = await self.version()
        row = await self.db.get(MaterializedAnalytics, key)
        data = jsonable_encoder(payload)
        if row:
            row.version = v
            row.payload = data
        else:
            self.db.add(MaterializedAnalytics(key=key, version=v, payload=data))
        await self.db.flush()
