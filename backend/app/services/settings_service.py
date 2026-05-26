"""集成配置服务 — 网页可更新，DB 覆盖 .env。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.models import AppSetting

SECRET_KEYS = {
    "tr_pin",
    "paypal_client_secret",
    "finapi_client_secret",
    "finapi_user_password",
    "market_price_api_key",
}

INTEGRATION_SCHEMA: Dict[str, Dict[str, Any]] = {
    "trade_republic": {
        "label": "Trade Republic",
        "fields": {
            "tr_phone": {"label": "手机号", "type": "text", "secret": False},
            "tr_pin": {"label": "PIN", "type": "password", "secret": True},
            "tr_auto_sync_hours": {"label": "自动同步间隔（小时，0=关闭）", "type": "number", "secret": False},
            "tr_waf_token": {"label": "WAF Token", "type": "text", "secret": False},
        },
    },
    "paypal": {
        "label": "PayPal",
        "fields": {
            "paypal_client_id": {"label": "Client ID", "type": "text", "secret": False},
            "paypal_client_secret": {"label": "Client Secret", "type": "password", "secret": True},
            "paypal_mode": {"label": "模式 (sandbox/live)", "type": "text", "secret": False},
            "paypal_sync_sandbox": {"label": "沙盒环境同步余额", "type": "boolean", "secret": False},
            "paypal_sync_transactions": {"label": "同步交易历史", "type": "boolean", "secret": False},
            "paypal_transaction_start_date": {"label": "交易回溯起始日", "type": "text", "secret": False},
            "paypal_transaction_lookback_days": {"label": "最大回溯天数", "type": "number", "secret": False},
        },
    },
    "finapi": {
        "label": "FinAPI（德意志银行）",
        "fields": {
            "finapi_client_id": {"label": "Client ID", "type": "text", "secret": False},
            "finapi_client_secret": {"label": "Client Secret", "type": "password", "secret": True},
            "finapi_access_url": {"label": "Access URL", "type": "text", "secret": False},
            "finapi_webform_url": {"label": "Web Form URL", "type": "text", "secret": False},
            "finapi_bank_id": {"label": "银行 ID（可选）", "type": "text", "secret": False},
            "finapi_user_id": {"label": "User ID（可选）", "type": "text", "secret": False},
            "finapi_user_password": {"label": "User Password（可选）", "type": "password", "secret": True},
            "finapi_redirect_url": {"label": "授权后跳转 URL", "type": "text", "secret": False},
        },
    },
    "market": {
        "label": "行情 API",
        "fields": {
            "market_price_api_key": {"label": "Alpha Vantage API Key", "type": "password", "secret": True},
        },
    },
}


def _mask(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 4:
        return "****"
    return value[:2] + "****" + value[-2:]


def _coerce_env_value(key: str, raw: str) -> Any:
    env = get_settings()
    default = getattr(env, key, "")
    if isinstance(default, bool):
        return raw.lower() in ("1", "true", "yes", "on")
    if isinstance(default, int):
        try:
            return int(raw)
        except ValueError:
            return default
    return raw


@dataclass
class EffectiveSettings:
    """合并 .env 与 DB 覆盖后的有效配置。"""

    tr_phone: str = ""
    tr_pin: str = ""
    tr_data_dir: str = "./data/tr"
    tr_waf_token: str = "awswaf"
    tr_auto_sync_hours: int = 6

    paypal_client_id: str = ""
    paypal_client_secret: str = ""
    paypal_mode: str = "sandbox"
    paypal_sync_sandbox: bool = False
    paypal_sync_transactions: bool = True
    paypal_transaction_start_date: str = "2025-01-01"
    paypal_transaction_lookback_days: int = 1095

    finapi_client_id: str = ""
    finapi_client_secret: str = ""
    finapi_access_url: str = "https://sandbox.finapi.io"
    finapi_webform_url: str = "https://webform-sandbox.finapi.io"
    finapi_bank_id: str = ""
    finapi_user_id: str = ""
    finapi_user_password: str = ""
    finapi_redirect_url: str = "http://localhost:3000?finapi=connected"
    finapi_callback_url: str = "http://localhost:8000/api/v1/integrations/finapi/callback"

    market_price_api_key: str = ""
    market_price_api_url: str = "https://www.alphavantage.co/query"

    @classmethod
    def from_env(cls) -> "EffectiveSettings":
        env = get_settings()
        return cls(
            tr_phone=env.tr_phone,
            tr_pin=env.tr_pin,
            tr_data_dir=env.tr_data_dir,
            tr_waf_token=env.tr_waf_token,
            tr_auto_sync_hours=env.tr_auto_sync_hours,
            paypal_client_id=env.paypal_client_id,
            paypal_client_secret=env.paypal_client_secret,
            paypal_mode=env.paypal_mode,
            paypal_sync_sandbox=env.paypal_sync_sandbox,
            paypal_sync_transactions=env.paypal_sync_transactions,
            paypal_transaction_start_date=env.paypal_transaction_start_date,
            paypal_transaction_lookback_days=env.paypal_transaction_lookback_days,
            finapi_client_id=env.finapi_client_id,
            finapi_client_secret=env.finapi_client_secret,
            finapi_access_url=env.finapi_access_url,
            finapi_webform_url=env.finapi_webform_url,
            finapi_bank_id=env.finapi_bank_id,
            finapi_user_id=env.finapi_user_id,
            finapi_user_password=env.finapi_user_password,
            finapi_redirect_url=env.finapi_redirect_url,
            finapi_callback_url=env.finapi_callback_url,
            market_price_api_key=env.market_price_api_key,
            market_price_api_url=env.market_price_api_url,
        )

    @classmethod
    async def load(cls, db: AsyncSession) -> "EffectiveSettings":
        base = cls.from_env()
        overrides = await SettingsService(db).get_raw_overrides()
        for key, raw in overrides.items():
            if not hasattr(base, key) or not raw:
                continue
            setattr(base, key, _coerce_env_value(key, raw))
        return base

    @property
    def tr_configured(self) -> bool:
        return bool(self.tr_phone and self.tr_pin)

    @property
    def tr_auto_sync_enabled(self) -> bool:
        return self.tr_configured and self.tr_auto_sync_hours > 0

    @property
    def paypal_configured(self) -> bool:
        return bool(self.paypal_client_id and self.paypal_client_secret)

    @property
    def paypal_base_url(self) -> str:
        if self.paypal_mode.lower() == "live":
            return "https://api-m.paypal.com"
        return "https://api-m.sandbox.paypal.com"

    @property
    def finapi_configured(self) -> bool:
        return bool(self.finapi_client_id and self.finapi_client_secret)

    @property
    def finapi_sandbox(self) -> bool:
        return "sandbox" in self.finapi_access_url.lower()


class SettingsService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_raw_overrides(self) -> Dict[str, str]:
        result = await self.db.execute(select(AppSetting))
        return {row.key: row.value for row in result.scalars().all()}

    async def get_integrations_view(self) -> dict:
        env = get_settings()
        overrides = await self.get_raw_overrides()
        effective = await EffectiveSettings.load(self.db)

        integrations: List[dict] = []
        for integration_id, meta in INTEGRATION_SCHEMA.items():
            fields_out = []
            for field_key, field_meta in meta["fields"].items():
                env_val = getattr(env, field_key, "")
                stored = overrides.get(field_key)
                effective_val = getattr(effective, field_key, env_val)
                display = effective_val
                if field_meta.get("secret") and effective_val:
                    display = _mask(str(effective_val))
                fields_out.append(
                    {
                        "key": field_key,
                        "label": field_meta["label"],
                        "type": field_meta["type"],
                        "secret": field_meta.get("secret", False),
                        "value": display,
                        "configured": bool(str(effective_val).strip()) if field_meta.get("secret") else True,
                        "source": "database" if field_key in overrides and overrides[field_key] else "env",
                    }
                )
            integrations.append(
                {
                    "id": integration_id,
                    "label": meta["label"],
                    "fields": fields_out,
                }
            )

        return {
            "integrations": integrations,
            "status": {
                "tr_configured": effective.tr_configured,
                "paypal_configured": effective.paypal_configured,
                "finapi_configured": effective.finapi_configured,
                "paypal_mode": effective.paypal_mode,
            },
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }

    async def update_integrations(self, payload: Dict[str, Any]) -> dict:
        overrides = await self.get_raw_overrides()
        allowed_keys = {
            field_key
            for meta in INTEGRATION_SCHEMA.values()
            for field_key in meta["fields"]
        }

        for key, value in payload.items():
            if key not in allowed_keys:
                continue
            if value is None or value == "":
                existing = overrides.get(key)
                if existing:
                    row = await self.db.get(AppSetting, key)
                    if row:
                        await self.db.delete(row)
                continue
            if isinstance(value, bool):
                stored = "true" if value else "false"
            else:
                stored = str(value).strip()
            row = await self.db.get(AppSetting, key)
            if row:
                row.value = stored
            else:
                self.db.add(AppSetting(key=key, value=stored))

        await self.db.flush()
        get_settings.cache_clear()
        return await self.get_integrations_view()
