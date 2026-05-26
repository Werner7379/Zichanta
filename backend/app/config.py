"""应用配置模块 — 基于环境变量的集中配置管理。"""

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict

_BACKEND_DIR = Path(__file__).resolve().parent.parent
_ENV_FILE = _BACKEND_DIR / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(_ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # 应用
    app_env: str = "development"
    secret_key: str = "change-me"
    cors_origins: str = "http://localhost:3000"

    # 数据库
    database_url: str = "postgresql+asyncpg://zct:zct_secret@localhost:5432/net_worth"

    # ECB 汇率
    ecb_api_url: str = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"

    # Deutsche Bank — 通过 FinAPI 聚合（推荐）
    finapi_client_id: str = ""
    finapi_client_secret: str = ""
    finapi_access_url: str = "https://sandbox.finapi.io"
    finapi_webform_url: str = "https://webform-sandbox.finapi.io"
    finapi_bank_id: str = ""  # 可选，留空则自动搜索 Deutsche Bank
    finapi_user_id: str = ""
    finapi_user_password: str = ""
    finapi_redirect_url: str = "http://localhost:3000?finapi=connected"
    finapi_callback_url: str = "http://localhost:8000/api/v1/integrations/finapi/callback"

    # Deutsche Bank PSD2 直连（已弃用，保留兼容）
    psd2_db_client_id: str = ""
    psd2_db_client_secret: str = ""
    psd2_db_redirect_uri: str = "http://localhost:8000/api/v1/sync/psd2/deutsche-bank/callback"
    psd2_db_token_url: str = ""
    psd2_db_accounts_url: str = ""
    psd2_db_transactions_url: str = ""

    # PayPal
    paypal_client_id: str = ""
    paypal_client_secret: str = ""
    paypal_mode: str = "sandbox"
    # 沙盒环境返回的是测试余额（常见 €5000），默认不同步；正式环境或设为 true 才写入净资产
    paypal_sync_sandbox: bool = False
    # 同步时是否通过 Transaction Search API 拉取交易历史
    paypal_sync_transactions: bool = True
    # 交易回溯起始日（ISO 日期，如 2025-01-01）
    paypal_transaction_start_date: str = "2025-01-01"
    # 最大回溯天数（与 start_date 取较晚者作为实际起点）
    paypal_transaction_lookback_days: int = 1095

    # 市场价格 API
    market_price_api_key: str = ""
    market_price_api_url: str = "https://www.alphavantage.co/query"

    # 缓存（可选 Redis；留空则使用进程内缓存）
    redis_url: str = ""

    # Trade Republic（pytr 非官方 API）
    tr_phone: str = ""
    tr_pin: str = ""
    tr_data_dir: str = "./data/tr"
    tr_waf_token: str = "awswaf"  # awswaf 或 playwright
    tr_auto_sync_hours: int = 6  # 0 = 关闭定时同步

    @property
    def tr_configured(self) -> bool:
        return bool(self.tr_phone and self.tr_pin)

    @property
    def tr_auto_sync_enabled(self) -> bool:
        return self.tr_configured and self.tr_auto_sync_hours > 0

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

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

    @property
    def psd2_db_configured(self) -> bool:
        return bool(
            self.psd2_db_client_id
            and self.psd2_db_client_secret
            and self.psd2_db_token_url
            and self.psd2_db_accounts_url
        )

    @property
    def paypal_configured(self) -> bool:
        return bool(self.paypal_client_id and self.paypal_client_secret)


@lru_cache
def get_settings() -> Settings:
    return Settings()
