"""Yahoo ticker 解析与价格合理性校验。"""

from decimal import Decimal

from app.services.market_data_service import (
    MarketDataService,
    _infer_ticker_currency,
    _yahoo_ticker_candidates_from_instrument,
)


def test_us_isin_skips_bare_symbol_on_european_exchange():
    instrument = {
        "exchanges": [
            {
                "slug": "LSX",
                "symbolAtExchange": "ORC",
            },
            {
                "slug": "NMS",
                "symbolAtExchange": "ORCL",
            },
        ]
    }
    candidates = _yahoo_ticker_candidates_from_instrument(
        instrument, isin="US68389X1054"
    )
    assert "ORCL" in candidates
    assert "ORC.DE" in candidates
    assert "ORC" not in candidates


def test_price_ratio_sane_rejects_orc_vs_oracle_sell():
    sell_price = Decimal("166.08")
    wrong_orc = Decimal("6.76")
    ok_orcl = Decimal("192.08")
    ok_orc_de = Decimal("167.60")

    assert not MarketDataService._price_ratio_sane(wrong_orc, sell_price)
    assert MarketDataService._price_ratio_sane(ok_orcl, sell_price)
    assert MarketDataService._price_ratio_sane(ok_orc_de, sell_price)


def test_infer_ticker_currency():
    assert _infer_ticker_currency("1810.HK") == "HKD"
    assert _infer_ticker_currency("ORC.DE") == "EUR"
    assert _infer_ticker_currency("ORCL") == "USD"
    assert _infer_ticker_currency("XIACF") == "USD"


def test_convert_hkd_to_eur():
    import asyncio

    async def run() -> None:
        svc = MarketDataService()

        async def fake_units(currency: str):
            if currency == "HKD":
                return Decimal("8.4")
            return None

        svc._units_of_currency_per_eur = fake_units  # type: ignore[method-assign]
        eur = await svc.convert_to_eur(Decimal("29.4"), "HKD")
        assert eur == Decimal("3.5000")

    asyncio.run(run())


def test_is_derivative_instrument():
    from app.services.market_data_service import is_derivative_instrument

    assert is_derivative_instrument("Long Faktor Optionsschein 10") is True
    assert is_derivative_instrument("Apple Inc.", "STOCK") is False
    assert is_derivative_instrument("Micron", "DERIVATIVE") is True


def test_tr_pick_ask_price_from_bar():
    from app.services.tr_pytr_service import TradeRepublicPytrService

    bar = {"ask": "0.019", "close": "0.015", "bid": "0.014"}
    assert TradeRepublicPytrService._pick_price_from_bar(bar) == Decimal("0.0190")


def test_tr_bucket_chart_points():
    from app.services.tr_pytr_service import TradeRepublicPytrService

    points = [
        {"recorded_at": "2026-05-22T09:40:00+00:00", "price": Decimal("0.01")},
        {"recorded_at": "2026-05-22T09:45:00+00:00", "price": Decimal("0.02")},
        {"recorded_at": "2026-05-22T09:55:00+00:00", "price": Decimal("0.03")},
    ]
    out = TradeRepublicPytrService._bucket_chart_points(points, 10)
    assert len(out) == 2
