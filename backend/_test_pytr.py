"""Temporary script to inspect pytr response formats."""
import asyncio
import json
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(".env")
phone = os.getenv("TR_PHONE", "")
pin = os.getenv("TR_PIN", "")
out = Path("_test_pytr_out.json")
result: dict = {"configured": bool(phone and pin)}

if not phone:
    out.write_text(json.dumps(result, indent=2))
    raise SystemExit(0)

from pytr.api import TradeRepublicApi

tr = TradeRepublicApi(
    phone_no=phone,
    pin=pin,
    save_cookies=True,
    cookies_file="data/tr/cookies.test.txt",
    waf_token=os.getenv("TR_WAF_TOKEN"),
)
if not tr.resume_websession():
    result["connected"] = False
    out.write_text(json.dumps(result, indent=2))
    raise SystemExit(0)

result["connected"] = True
isin = "US67066G1040"


async def main():
    await tr.instrument_details(isin)
    sub_id, sub, resp = await tr.recv()
    exchange = (resp.get("exchangeIds") or ["LSX"])[0]
    result["exchange"] = exchange
    await tr.unsubscribe(sub_id)

    await tr.stock_details(isin)
    _, _, sd = await tr.recv()
    result["stock_details"] = sd

    await tr.performance_history(isin, "1d", exchange=exchange)
    _, sub3, hist = await tr.recv()
    result["history_1d_type"] = sub3.get("type")
    result["history_1d"] = hist

    await tr.performance_history(isin, "1y", exchange=exchange)
    _, _, hist1y = await tr.recv()
    result["history_1y_sample"] = hist1y

    await tr.close()


asyncio.run(main())
out.write_text(json.dumps(result, indent=2, default=str))
