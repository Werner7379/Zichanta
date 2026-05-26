"""调试 TR 持仓拉取 — 查看 pytr 返回的原始数据。"""
import asyncio
import json
from pathlib import Path

from app.config import Settings
from pytr.api import TradeRepublicApi
from pytr.portfolio import Portfolio


def main() -> None:
    s = Settings()
    safe_phone = s.tr_phone.replace("+", "").replace("/", "_")
    cookies = Path(s.tr_data_dir) / f"cookies.{safe_phone}.txt"
    tr = TradeRepublicApi(
        phone_no=s.tr_phone,
        pin=s.tr_pin,
        save_cookies=True,
        cookies_file=str(cookies),
        waf_token=s.tr_waf_token,
    )
    print("session_ok:", tr.resume_websession())

    async def load_raw() -> tuple[list, list]:
        """拉取 compactPortfolio 原始数据（不依赖 ticker 超时过滤）。"""
        recv = 0
        portfolio_raw: list = []
        cash_raw = None
        await tr.compact_portfolio()
        recv += 1
        await tr.cash()
        recv += 1
        while recv > 0:
            sub_id, sub, resp = await tr.recv()
            if sub["type"] == "compactPortfolio":
                recv -= 1
                portfolio_raw = resp.get("positions", [])
            elif sub["type"] == "cash":
                recv -= 1
                cash_raw = resp
            await tr.unsubscribe(sub_id)
        await tr.close()
        return portfolio_raw, cash_raw

    raw_positions, cash = asyncio.run(load_raw())
    print("\n=== compactPortfolio 原始持仓 ===")
    print("count:", len(raw_positions))
    for pos in raw_positions:
        name = pos.get("shortName") or pos.get("name") or pos.get("instrumentId")
        if any(k in str(name) for k in ("Micron", "Optionsschein", "option")):
            print(json.dumps(pos, ensure_ascii=False, default=str))

    print("\n=== pytr Portfolio.portfolio_loop 结果 ===")
    tr2 = TradeRepublicApi(
        phone_no=s.tr_phone,
        pin=s.tr_pin,
        save_cookies=True,
        cookies_file=str(cookies),
        waf_token=s.tr_waf_token,
    )
    tr2.resume_websession()
    p = Portfolio(tr2, lang="de")
    asyncio.run(p.portfolio_loop())
    print("count:", len(p.portfolio))
    for pos in p.portfolio:
        name = pos.get("name") or ""
        if "Micron" in name or "Optionsschein" in name:
            print(json.dumps({k: str(v) for k, v in pos.items()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
