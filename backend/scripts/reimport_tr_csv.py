"""从 pytr / TR 官方导出 CSV 重新导入或回填税费。

用法:
    python scripts/reimport_tr_csv.py [csv路径]

默认使用 ../rechnung/Transaction export.csv
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CSV = BACKEND_ROOT.parent / "rechnung" / "Transaction export.csv"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.database import AsyncSessionLocal
from app.models import AssetSource
from app.services.net_worth_service import NetWorthService
from app.services.portfolio_service import PortfolioService
from app.services.transaction_dedupe_service import TransactionDedupeService


async def reimport_csv(csv_path: Path) -> dict:
    if not csv_path.is_file():
        raise FileNotFoundError(f"找不到 CSV 文件: {csv_path}")

    from app.database import ensure_schema
    await ensure_schema()

    text = csv_path.read_text(encoding="utf-8-sig")
    rows = list(csv.DictReader(text.splitlines()))

    async with AsyncSessionLocal() as db:
        svc = PortfolioService(db)
        imported, skipped, updated, errors = await svc.replace_tr_transactions_from_official_csv(rows)

        removed, kept = await TransactionDedupeService(db).dedupe_source(AssetSource.TRADE_REPUBLIC)
        await NetWorthService(db).create_snapshot()
        await db.commit()

    return {
        "csv": str(csv_path),
        "rows": len(rows),
        "imported": imported,
        "updated": updated,
        "skipped": skipped,
        "dedupe_removed": removed,
        "dedupe_kept": kept,
        "errors": errors,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="重新导入 TR 交易 CSV（回填 taxes）")
    parser.add_argument(
        "csv_path",
        nargs="?",
        type=Path,
        default=DEFAULT_CSV,
        help=f"CSV 路径（默认: {DEFAULT_CSV}）",
    )
    args = parser.parse_args()

    stats = asyncio.run(reimport_csv(args.csv_path))
    print(f"CSV: {stats['csv']}")
    print(f"读取行数: {stats['rows']}")
    print(f"新导入: {stats['imported']}")
    print(f"回填更新: {stats['updated']}")
    print(f"跳过/无变化: {stats['skipped']}")
    print(f"去重删除: {stats['dedupe_removed']}")
    if stats["errors"]:
        print(f"错误 ({len(stats['errors'])}):")
        for err in stats["errors"][:20]:
            print(f"  - {err}")
        if len(stats["errors"]) > 20:
            print(f"  ... 另有 {len(stats['errors']) - 20} 条")
    else:
        print("无错误")


if __name__ == "__main__":
    main()
