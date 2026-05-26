"""FinAPI 服务 — 通过 finAPI Access + Web Form 2.0 连接银行（含德意志银行）。"""

import logging
import secrets
import string
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from urllib.parse import quote

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import OAuthToken
from app.services.settings_service import EffectiveSettings

logger = logging.getLogger(__name__)


class FinAPIService:
    """finAPI OAuth、用户管理与账户拉取。"""

    def __init__(self, db: AsyncSession):
        self.db = db
        self._effective: EffectiveSettings | None = None

    async def _settings(self) -> EffectiveSettings:
        if self._effective is None:
            self._effective = await EffectiveSettings.load(self.db)
        return self._effective

    @property
    def settings(self) -> EffectiveSettings:
        return self._effective or EffectiveSettings.from_env()

    @property
    def configured(self) -> bool:
        if self._effective:
            return self._effective.finapi_configured
        return get_settings().finapi_configured

    async def _request_json(
        self,
        method: str,
        base: str,
        path: str,
        *,
        token: Optional[str] = None,
        json: Optional[dict] = None,
    ) -> Any:
        headers = {"Accept": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if json is not None:
            headers["Content-Type"] = "application/json"

        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.request(
                method,
                f"{base.rstrip('/')}{path}",
                headers=headers,
                json=json,
            )
            if response.status_code >= 400:
                logger.error("FinAPI 请求失败 %s %s: %s", method, path, response.text)
                response.raise_for_status()
            return response.json() if response.content else {}

    async def _request_form(
        self,
        base: str,
        path: str,
        data: dict,
    ) -> dict:
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                f"{base.rstrip('/')}{path}",
                data=data,
                headers={"Accept": "application/json"},
            )
            if response.status_code >= 400:
                logger.error("FinAPI OAuth 失败: %s", response.text)
                response.raise_for_status()
            return response.json()

    async def get_client_token(self) -> str:
        await self._settings()
        """获取 Client Credentials 令牌。"""
        data = await self._request_form(
            self.settings.finapi_access_url,
            "/oauth/token",
            {
                "grant_type": "client_credentials",
                "client_id": self.settings.finapi_client_id,
                "client_secret": self.settings.finapi_client_secret,
            },
        )
        return data["access_token"]

    async def _get_user_record(self) -> Optional[OAuthToken]:
        stmt = select(OAuthToken).where(OAuthToken.provider == "finapi")
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    @staticmethod
    def _gen_password(length: int = 24) -> str:
        alphabet = string.ascii_letters + string.digits
        return "".join(secrets.choice(alphabet) for _ in range(length))

    async def ensure_user(self) -> OAuthToken:
        """确保 finAPI 用户已创建并保存在本地。"""
        record = await self._get_user_record()
        if record and record.token_metadata:
            return record

        client_token = await self.get_client_token()
        user_id = self.settings.finapi_user_id or f"zct-user-{secrets.token_hex(4)}"
        password = self.settings.finapi_user_password or self._gen_password()

        try:
            await self._request_json(
                "POST",
                self.settings.finapi_access_url,
                "/api/v2/users",
                token=client_token,
                json={
                    "id": user_id,
                    "password": password,
                    "email": f"{user_id}@localhost.local",
                    "isAutoUpdateEnabled": True,
                },
            )
        except httpx.HTTPStatusError as e:
            if e.response.status_code not in (409, 422):
                raise

        if record is None:
            record = OAuthToken(
                provider="finapi",
                access_token="",
                token_metadata={"user_id": user_id, "password": password},
            )
            self.db.add(record)
        else:
            record.token_metadata = {"user_id": user_id, "password": password}
        await self.db.flush()
        return record

    async def get_user_token(self, force_refresh: bool = False) -> str:
        """获取 User Password Grant 令牌。"""
        record = await self.ensure_user()
        meta = record.token_metadata or {}

        if (
            not force_refresh
            and record.access_token
            and record.expires_at
            and record.expires_at > datetime.now(timezone.utc) + timedelta(minutes=2)
        ):
            return record.access_token

        data = await self._request_form(
            self.settings.finapi_access_url,
            "/oauth/token",
            {
                "grant_type": "password",
                "client_id": self.settings.finapi_client_id,
                "client_secret": self.settings.finapi_client_secret,
                "username": meta["user_id"],
                "password": meta["password"],
            },
        )
        record.access_token = data["access_token"]
        record.expires_at = datetime.now(timezone.utc) + timedelta(seconds=data.get("expires_in", 3600))
        await self.db.flush()
        return record.access_token

    async def search_bank_id(self, query: str = "Deutsche Bank") -> int:
        """搜索银行 ID，默认查找德意志银行。"""
        if self.settings.finapi_bank_id:
            return int(self.settings.finapi_bank_id)

        if self.settings.finapi_sandbox:
            query = "finAPI Test Bank"

        token = await self.get_user_token()
        data = await self._request_json(
            "GET",
            self.settings.finapi_access_url,
            f"/api/v2/banks?search={quote(query)}&page=1&perPage=10",
            token=token,
        )
        banks = data.get("banks", [])
        if not banks:
            raise RuntimeError(f"未找到银行: {query}")

        for bank in banks:
            name = bank.get("name", "").lower()
            if "deutsche bank" in name and "noris" not in name and "postbank" not in name:
                return bank["id"]
        return banks[0]["id"]

    async def create_bank_connection_web_form(self) -> dict:
        """创建 Web Form，让用户在 finAPI 页面登录德银并授权。"""
        token = await self.get_user_token()
        bank_id = await self.search_bank_id()

        payload: dict = {
            "bank": {"id": bank_id},
            "bankConnectionName": "资产塔 - 德意志银行",
            "accountTypes": ["CHECKING", "SAVINGS"],
            "allowedInterfaces": ["XS2A", "FINTS_SERVER", "WEB_SCRAPER"],
            "redirectUrl": self.settings.finapi_redirect_url,
        }
        if self.settings.finapi_callback_url:
            payload["callbacks"] = {"finalised": self.settings.finapi_callback_url}

        return await self._request_json(
            "POST",
            self.settings.finapi_webform_url,
            "/api/webForms/bankConnectionImport",
            token=token,
            json=payload,
        )

    async def fetch_accounts(self) -> list[dict]:
        """拉取已连接银行账户及余额。"""
        token = await self.get_user_token()
        data = await self._request_json(
            "GET",
            self.settings.finapi_access_url,
            "/api/v2/accounts",
            token=token,
        )
        return data.get("accounts", [])
