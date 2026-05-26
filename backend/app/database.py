"""数据库连接与会话管理。"""

from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import get_settings

settings = get_settings()

_connect_args = {}
if settings.database_url.startswith("sqlite"):
    _connect_args = {"check_same_thread": False}

engine = create_async_engine(
    settings.database_url,
    echo=settings.app_env == "development",
    pool_pre_ping=True,
    connect_args=_connect_args,
)

AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    pass


async def ensure_schema() -> None:
    """创建缺失表，并为已有 SQLite 库补上新列。"""
    import sqlalchemy as sa

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

        def _patch_columns(sync_conn) -> None:
            inspector = sa.inspect(sync_conn)
            if not inspector.has_table("portfolio_transactions"):
                return
            columns = {col["name"] for col in inspector.get_columns("portfolio_transactions")}
            if "taxes" not in columns:
                sync_conn.execute(
                    sa.text(
                        "ALTER TABLE portfolio_transactions "
                        "ADD COLUMN taxes NUMERIC(20, 4) NOT NULL DEFAULT 0"
                    )
                )
            if "metadata_json" not in columns:
                sync_conn.execute(
                    sa.text("ALTER TABLE portfolio_transactions ADD COLUMN metadata_json JSON")
                )

        await conn.run_sync(_patch_columns)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
