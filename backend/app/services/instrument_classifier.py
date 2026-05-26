"""统一标的分类器。"""

from __future__ import annotations

import re
from enum import Enum
from typing import Optional


_ISIN_RE = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")


class InstrumentClass(str, Enum):
    STOCK = "STOCK"
    FUND = "FUND"
    DERIVATIVE = "DERIVATIVE"
    CASH = "CASH"
    UNKNOWN = "UNKNOWN"


class InstrumentClassifier:
    """统一标的分类入口，避免各服务判定分叉。"""

    @staticmethod
    def is_isin(symbol: Optional[str]) -> bool:
        return bool(_ISIN_RE.match((symbol or "").upper().strip()))

    @staticmethod
    def classify(
        *,
        symbol: Optional[str],
        name: Optional[str],
        asset_class: Optional[str] = None,
    ) -> InstrumentClass:
        ac = (asset_class or "").upper().strip()
        if ac in InstrumentClass.__members__:
            return InstrumentClass[ac]
        if ac == "ETF":
            return InstrumentClass.FUND

        sym = (symbol or "").upper().strip()
        if sym in {"CASH", "CASH_EUR", "EUR", "USD"}:
            return InstrumentClass.CASH

        upper = (name or "").upper()
        if any(k in upper for k in ("ETF", "UCITS", "FUND")):
            return InstrumentClass.FUND

        if any(
            k in upper
            for k in (
                "OPTIONSSCHEIN",
                "DERIVATIVE",
                "WARRANT",
                "FAKTOR",
                " FACTOR",
                "KNOCK-OUT",
                "KNOCKOUT",
            )
        ) or upper.startswith("FACTOR"):
            return InstrumentClass.DERIVATIVE

        if InstrumentClassifier.is_isin(sym):
            return InstrumentClass.STOCK
        if sym:
            return InstrumentClass.STOCK
        return InstrumentClass.UNKNOWN

    @staticmethod
    def is_derivative(
        *,
        symbol: Optional[str],
        name: Optional[str],
        asset_class: Optional[str] = None,
    ) -> bool:
        return (
            InstrumentClassifier.classify(
                symbol=symbol,
                name=name,
                asset_class=asset_class,
            )
            == InstrumentClass.DERIVATIVE
        )
