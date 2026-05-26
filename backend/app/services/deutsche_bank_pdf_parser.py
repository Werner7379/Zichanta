"""德意志银行 PDF 解析 — Kontoauszug / Umsätze 导出转为 CSV 行。"""

from __future__ import annotations

import io
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import List, Optional

logger = logging.getLogger(__name__)

DATE_RE = re.compile(r"\d{2}\.\d{2}\.\d{4}")
GERMAN_AMOUNT_RE = re.compile(r"-?\s*(?:\d{1,3}(?:\.\d{3})*|\d+),\d{2}")
BOOKING_START_RE = re.compile(
    r"^(\d{2}\.\d{2}\.\d{4})\s+(\d{2}\.\d{2}\.\d{4})\s+(.*)$"
)
IBAN_RE = re.compile(r"DE\s?\d{2}\s?(?:\d{4}\s?){4}\d{2,4}|DE\d{20,22}")
DATE_ONLY_RE = re.compile(r"^\d{2}\.\d{2}\.\d{4}$")
AMOUNT_EUR_LINE_RE = re.compile(
    r"^(-?\d{1,3}(?:\.\d{3})*,\d{2})\s*EUR\s*$",
    re.IGNORECASE,
)
Gesamtsaldo_RE = re.compile(
    r"Gesamtsaldo\s+(-?\d{1,3}(?:\.\d{3})*,\d{2})",
    re.IGNORECASE,
)
FOOTER_MARKERS = (
    "filialnummer",
    "kontonummer",
    "neuer saldo",
    "alter saldo",
    "summe soll",
    "summe haben",
    "seite ",
    "übertrag",
    "kontoauszug erstellt",
)


@dataclass
class PdfParseResult:
    rows: List[dict] = field(default_factory=list)
    format: str = "unknown"
    opening_balance: Optional[Decimal] = None
    closing_balance: Optional[Decimal] = None
    iban: Optional[str] = None
    warnings: List[str] = field(default_factory=list)


def parse_deutsche_bank_pdf(content: bytes) -> PdfParseResult:
    """从德银 PDF 提取交易行，输出与 CSV 导入兼容的字典列表。"""
    text = _extract_text(content)
    if not text or len(text.strip()) < 20:
        return PdfParseResult(warnings=["PDF 文本为空，可能是扫描件或加密文件"])

    normalized = _normalize_text(text)
    result = PdfParseResult()

    if _looks_like_finanzuebersicht(text):
        result.rows = _parse_finanzuebersicht_text(text)
        result.format = "finanzuebersicht"
        result.closing_balance = _extract_gesamtsaldo(text)
        if result.rows:
            result.rows = _sort_rows_by_date(result.rows)
    else:
        result.iban = _extract_iban(normalized)
        result.opening_balance = _extract_balance(normalized, ("alter saldo", "anfangssaldo"))
        result.closing_balance = _extract_balance(
            normalized, ("neuer saldo", "endsaldo", "schlusssaldo")
        )

        table_rows = _parse_from_tables(content)
        if table_rows:
            result.rows = table_rows
            result.format = "table"
        elif _looks_like_kontoauszug(normalized):
            result.rows = _parse_kontoauszug_text(normalized)
            result.format = "kontoauszug"
        elif _looks_like_umsaetze(normalized):
            result.rows = _parse_umsaetze_text(normalized)
            result.format = "umsaetze"
        else:
            result.rows = _parse_kontoauszug_text(normalized)
            if not result.rows:
                result.rows = _parse_umsaetze_text(normalized)
            result.format = "generic"

        if result.rows and result.opening_balance is not None:
            result.rows = _sort_rows_by_date(result.rows)
            result.rows = _attach_running_balance(result.rows, result.opening_balance)

    if not result.rows:
        result.warnings.append(
            "未能识别交易行。请确认 PDF 来自德银网银（Finanzübersicht、Kontoauszug 或 Umsätze）。"
        )

    return result


def _extract_text(content: bytes) -> str:
    chunks: List[str] = []

    try:
        import pdfplumber

        with pdfplumber.open(io.BytesIO(content)) as pdf:
            for page in pdf.pages:
                page_text = page.extract_text(x_tolerance=2, y_tolerance=2) or ""
                if page_text.strip():
                    chunks.append(page_text)
    except Exception as exc:
        logger.warning("pdfplumber 提取失败: %s", exc)

    if chunks and _text_quality_score("\n".join(chunks)) > 0.3:
        return "\n".join(chunks)

    try:
        import fitz

        doc = fitz.open(stream=content, filetype="pdf")
        pymupdf_chunks: List[str] = []
        for page in doc:
            pymupdf_chunks.append(page.get_text("text") or "")
        doc.close()
        fallback = "\n".join(pymupdf_chunks)
        if _text_quality_score(fallback) >= _text_quality_score("\n".join(chunks)):
            return fallback
    except Exception as exc:
        logger.warning("pymupdf 提取失败: %s", exc)

    return "\n".join(chunks)


def _text_quality_score(text: str) -> float:
    if not text:
        return 0.0
    alnum = sum(1 for c in text if c.isalnum() or c in ".,;- ")
    return alnum / max(len(text), 1)


def _normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    return text


def _extract_iban(text: str) -> Optional[str]:
    match = IBAN_RE.search(text.replace("\n", " "))
    if not match:
        return None
    return re.sub(r"\s+", "", match.group(0))


def _extract_balance(text: str, labels: tuple[str, ...]) -> Optional[Decimal]:
    lower = text.lower()
    for label in labels:
        pattern = re.compile(
            rf"{re.escape(label)}[\s:]*(-?\s*(?:\d{{1,3}}(?:\.\d{{3}})*|\d+),\d{{2}})",
            re.IGNORECASE,
        )
        match = pattern.search(lower)
        if match:
            return _parse_german_amount(match.group(1))
    return None


def _looks_like_kontoauszug(text: str) -> bool:
    lower = text.lower()
    return "kontoauszug" in lower or (
        "buchung" in lower and "valuta" in lower and "vorgang" in lower
    )


def _looks_like_umsaetze(text: str) -> bool:
    lower = text.lower()
    return "umsätze" in lower or "umsaetze" in lower or "buchungstag" in lower


def _looks_like_finanzuebersicht(text: str) -> bool:
    lower = text.lower()
    return "finanzübersicht" in lower or "finanzuebersicht" in lower


def _extract_gesamtsaldo(text: str) -> Optional[Decimal]:
    match = Gesamtsaldo_RE.search(text.replace("\n", " "))
    if not match:
        return None
    return _parse_german_amount(match.group(1))


def _is_finanzuebersicht_noise(line: str) -> bool:
    lower = line.lower().strip()
    if not lower:
        return True
    if lower == "eur":
        return True
    noise_fragments = (
        "finanzübersicht | deutsche bank",
        "finanzuebersicht | deutsche bank",
        "https://meine.deutsche-bank.de",
        "umsätze aller produkte",
        "aktuelle umsätze",
        "filter suche",
        "filter zurücksetzen",
        "filter zuruecksetzen",
        "hinweis zu debitkarten",
        "keine weiteren umsätze",
        "ihre finanzübersicht",
        "gesamtsaldo",
        " bis ",
    )
    if any(frag in lower for frag in noise_fragments):
        return True
    if re.match(r"^\d{4}/\d{1,2}/\d{1,2}\s+\d{1,2}:\d{2}", line):
        return True
    if re.match(r"^\d{1,2}\.\d{2}\.\d{4}\s+bis\s+\d{1,2}\.\d{2}\.\d{4}$", lower):
        return True
    return False


def _finanzuebersicht_debit_hint(purpose: str) -> bool:
    lower = purpose.lower()
    hints = (
        "abbuchung",
        "lastschrift",
        "kartenzahlung",
        "dauerauftrag an",
        "auszahlung",
        "belastung",
        "zahlung an",
        "amazon",
        "paypal",
        "lidl",
        "kontoabrechnung",
        "beitrag",
        "versicherung",
        "rechnung:",
        "rg-nr",
        "fee+",
    )
    return any(h in lower for h in hints)


def _parse_finanzuebersicht_text(text: str) -> List[dict]:
    """解析网银 Finanzübersicht 打印 PDF（按行：商户/说明 → 金额 EUR → 日期）。"""
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    lines = [ln for ln in lines if not _is_finanzuebersicht_noise(ln)]

    rows: List[dict] = []
    pending: List[dict] = []
    context_lines: List[str] = []
    forward_date: Optional[str] = None

    def emit(amount_str: str, purpose: str, booking_date: str) -> None:
        amount = _parse_german_amount(amount_str)
        if amount is None or amount == 0:
            return
        if amount > 0 and _finanzuebersicht_debit_hint(purpose):
            amount = -abs(amount)
        rows.append({
            "Buchungstag": booking_date,
            "Wertstellung": booking_date,
            "Verwendungszweck": (purpose or "银行交易")[:500],
            "Betrag": _format_german_amount(amount),
        })

    def flush_pending(booking_date: str) -> None:
        for item in pending:
            emit(item["amount"], item["purpose"], booking_date)
        pending.clear()

    for line in lines:
        if DATE_ONLY_RE.match(line):
            if pending:
                flush_pending(line)
                context_lines = []
                forward_date = None
                continue
            forward_date = line
            context_lines = []
            continue

        amount_match = AMOUNT_EUR_LINE_RE.match(line)
        if amount_match:
            amount_str = amount_match.group(1)
            purpose = " — ".join(context_lines).strip()
            if forward_date:
                emit(amount_str, purpose, forward_date)
                forward_date = None
                context_lines = []
            else:
                pending.append({"amount": amount_str, "purpose": purpose})
                context_lines = []
            continue

        context_lines.append(line)
        if len(context_lines) > 6:
            context_lines = context_lines[-6:]

    return rows


def _parse_from_tables(content: bytes) -> List[dict]:
    rows: List[dict] = []
    try:
        import pdfplumber
    except ImportError:
        return rows

    try:
        with pdfplumber.open(io.BytesIO(content)) as pdf:
            for page in pdf.pages:
                for table in page.extract_tables() or []:
                    if not table or len(table) < 2:
                        continue
                    header = [_clean_cell(c).lower() for c in table[0]]
                    if not any(
                        token in " ".join(header)
                        for token in ("buchung", "valuta", "datum", "betrag")
                    ):
                        continue
                    mapped = _map_table_headers(header)
                    if not mapped.get("date"):
                        continue
                    for raw_row in table[1:]:
                        parsed = _parse_table_row(raw_row, mapped)
                        if parsed:
                            rows.append(parsed)
    except Exception as exc:
        logger.warning("PDF 表格解析失败: %s", exc)

    return rows


def _clean_cell(value) -> str:
    if value is None:
        return ""
    return str(value).replace("\n", " ").strip()


def _map_table_headers(header: List[str]) -> dict:
    joined = " ".join(header)
    mapping: dict = {}

    if "buchungstag" in joined or ("buchung" in joined and "tag" in joined):
        mapping["date"] = next(i for i, h in enumerate(header) if "buch" in h)
    elif "buchung" in joined:
        mapping["date"] = next(i for i, h in enumerate(header) if "buch" in h)
    elif "datum" in joined:
        mapping["date"] = next(i for i, h in enumerate(header) if "datum" in h)

    if "valuta" in joined or "wertstellung" in joined:
        mapping["valuta"] = next(
            i for i, h in enumerate(header) if "valuta" in h or "wert" in h
        )

    if "verwendungszweck" in joined or "vorgang" in joined:
        mapping["purpose"] = next(
            i
            for i, h in enumerate(header)
            if "verwend" in h or "vorgang" in h or "beschreib" in h
        )

    for token, key in (("soll", "soll"), ("haben", "haben"), ("betrag", "amount")):
        if token in joined:
            mapping[key] = next(i for i, h in enumerate(header) if token in h)

    if "saldo" in joined:
        mapping["balance"] = next(i for i, h in enumerate(header) if "saldo" in h)

    return mapping


def _parse_table_row(raw_row: List, mapped: dict) -> Optional[dict]:
    cells = [_clean_cell(c) for c in raw_row]
    if not any(cells):
        return None

    date_idx = mapped.get("date")
    if date_idx is None or date_idx >= len(cells):
        return None
    booking = cells[date_idx]
    if not DATE_RE.fullmatch(booking):
        return None

    valuta = booking
    valuta_idx = mapped.get("valuta")
    if valuta_idx is not None and valuta_idx < len(cells) and DATE_RE.fullmatch(cells[valuta_idx]):
        valuta = cells[valuta_idx]

    purpose = ""
    purpose_idx = mapped.get("purpose")
    if purpose_idx is not None and purpose_idx < len(cells):
        purpose = cells[purpose_idx]

    amount: Optional[Decimal] = None
    soll_idx = mapped.get("soll")
    haben_idx = mapped.get("haben")
    amount_idx = mapped.get("amount")

    if soll_idx is not None and soll_idx < len(cells) and cells[soll_idx]:
        val = _parse_german_amount(cells[soll_idx])
        if val is not None:
            amount = -abs(val)
    if amount is None and haben_idx is not None and haben_idx < len(cells) and cells[haben_idx]:
        val = _parse_german_amount(cells[haben_idx])
        if val is not None:
            amount = abs(val)
    if amount is None and amount_idx is not None and amount_idx < len(cells):
        amount = _parse_german_amount(cells[amount_idx])

    if amount is None or amount == 0:
        return None

    row = {
        "Buchungstag": booking,
        "Wertstellung": valuta,
        "Verwendungszweck": purpose or "银行交易",
        "Betrag": _format_german_amount(amount),
    }

    balance_idx = mapped.get("balance")
    if balance_idx is not None and balance_idx < len(cells) and cells[balance_idx]:
        row["Saldo nach Buchung"] = cells[balance_idx]

    return row


def _parse_kontoauszug_text(text: str) -> List[dict]:
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    rows: List[dict] = []
    in_section = False
    current: Optional[dict] = None

    for line in lines:
        lower = line.lower()
        if "buchung" in lower and "valuta" in lower and "vorgang" in lower:
            in_section = True
            continue
        if not in_section:
            continue
        if _is_footer_line(lower):
            in_section = False
            if current:
                rows.append(current)
                current = None
            continue

        start = BOOKING_START_RE.match(line)
        if start:
            if current:
                rows.append(current)
            booking, valuta, rest = start.groups()
            parsed_amount, purpose = _split_amount_from_tail(rest)
            if parsed_amount is None:
                current = None
                continue
            current = {
                "Buchungstag": booking,
                "Wertstellung": valuta,
                "Verwendungszweck": purpose or "银行交易",
                "Betrag": _format_german_amount(parsed_amount),
            }
            continue

        if current and not DATE_RE.match(line):
            current["Verwendungszweck"] = (
                f"{current['Verwendungszweck']} {line}".strip()[:500]
            )

    if current:
        rows.append(current)

    return rows


def _parse_umsaetze_text(text: str) -> List[dict]:
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    rows: List[dict] = []
    current: Optional[dict] = None

    for line in lines:
        lower = line.lower()
        if _is_footer_line(lower):
            if current:
                rows.append(current)
                current = None
            continue

        date_match = DATE_RE.search(line)
        if not date_match:
            if current:
                current["Verwendungszweck"] = (
                    f"{current['Verwendungszweck']} {line}".strip()[:500]
                )
            continue

        amounts = GERMAN_AMOUNT_RE.findall(line)
        if not amounts:
            if current:
                current["Verwendungszweck"] = (
                    f"{current['Verwendungszweck']} {line}".strip()[:500]
                )
            continue

        booking = date_match.group(0)
        valuta = booking
        second_date = DATE_RE.search(line, date_match.end())
        if second_date:
            valuta = second_date.group(0)

        if len(amounts) >= 2:
            amount_raw = amounts[-2]
            balance_raw = amounts[-1]
        else:
            amount_raw = amounts[-1]
            balance_raw = None
        purpose = line
        for token in (booking, valuta, amount_raw, balance_raw or ""):
            purpose = purpose.replace(token, " ")
        purpose = re.sub(r"\s+", " ", purpose).strip()

        amount = _parse_german_amount(amount_raw)
        if amount is None or amount == 0:
            continue

        if current:
            rows.append(current)

        row = {
            "Buchungstag": booking,
            "Wertstellung": valuta,
            "Verwendungszweck": purpose or "银行交易",
            "Betrag": _format_german_amount(amount),
        }
        if balance_raw:
            row["Saldo nach Buchung"] = balance_raw.strip()
        current = row

    if current:
        rows.append(current)

    return rows


def _split_amount_from_tail(rest: str) -> tuple[Optional[Decimal], str]:
    """从 Kontoauszug 行尾解析 Soll/Haben 金额。"""
    rest = rest.strip()
    if not rest:
        return None, ""

    amounts = GERMAN_AMOUNT_RE.findall(rest)
    if not amounts:
        return None, rest

    if len(amounts) >= 2:
        soll = _parse_german_amount(amounts[-2])
        haben = _parse_german_amount(amounts[-1])
        if soll is not None and soll != 0 and (haben is None or haben == 0):
            amount = -abs(soll)
            purpose = rest
            for token in amounts[-2:]:
                purpose = purpose.replace(token, " ")
            return amount, re.sub(r"\s+", " ", purpose).strip()
        if haben is not None and haben != 0:
            amount = abs(haben)
            purpose = rest
            for token in amounts[-1:]:
                purpose = purpose.replace(token, " ")
            return amount, re.sub(r"\s+", " ", purpose).strip()

    amount = _parse_german_amount(amounts[-1])
    if amount is None:
        return None, rest

    purpose = rest.replace(amounts[-1], " ").strip()
    purpose = re.sub(r"\s+", " ", purpose)

    lower = purpose.lower()
    debit_hints = (
        "lastschrift",
        "kartenzahlung",
        "dauerauftrag an",
        "auszahlung",
        "abbuchung",
        "belastung",
        "zahlung an",
        "bezahl",
    )
    credit_hints = (
        "überweisung von",
        "ueberweisung von",
        "gutschrift",
        "einzahlung",
        "gehalt",
        "lohn",
        "rückerstattung",
    )
    if any(h in lower for h in debit_hints):
        amount = -abs(amount)
    elif any(h in lower for h in credit_hints):
        amount = abs(amount)

    return amount, purpose


def _sort_rows_by_date(rows: List[dict]) -> List[dict]:
    def sort_key(row: dict) -> tuple:
        raw = row.get("Buchungstag") or row.get("Wertstellung") or ""
        try:
            dt = datetime.strptime(raw.strip(), "%d.%m.%Y")
            return (dt, raw)
        except ValueError:
            return (datetime.min.replace(tzinfo=timezone.utc), raw)

    return sorted(rows, key=sort_key)


def _attach_running_balance(rows: List[dict], opening: Decimal) -> List[dict]:
    """无 Saldo 列时，用 Alter Saldo 回放每日余额。"""
    if any(row.get("Saldo nach Buchung") for row in rows):
        return rows

    balance = opening
    enriched: List[dict] = []
    for row in rows:
        amount = _parse_german_amount(str(row.get("Betrag", "")))
        if amount is None:
            enriched.append(row)
            continue
        balance = (balance + amount).quantize(Decimal("0.01"))
        new_row = dict(row)
        new_row["Saldo nach Buchung"] = _format_german_amount(balance)
        enriched.append(new_row)
    return enriched


def _is_footer_line(lower: str) -> bool:
    return any(marker in lower for marker in FOOTER_MARKERS)


def _parse_german_amount(raw: str) -> Optional[Decimal]:
    if not raw:
        return None
    cleaned = raw.strip().replace("€", "").replace("EUR", "")
    negative = cleaned.startswith("-") or cleaned.startswith("−")
    cleaned = cleaned.lstrip("-−").strip()
    if not cleaned or cleaned in {"-", "−"}:
        return None
    cleaned = cleaned.replace(" ", "")
    if "," in cleaned and "." in cleaned:
        cleaned = cleaned.replace(".", "").replace(",", ".")
    elif "," in cleaned:
        cleaned = cleaned.replace(",", ".")
    try:
        value = Decimal(cleaned)
    except Exception:
        return None
    return -value if negative else value


def _format_german_amount(value: Decimal) -> str:
    sign = "-" if value < 0 else ""
    absolute = abs(value).quantize(Decimal("0.01"))
    whole, _, frac = f"{absolute:.2f}".partition(".")
    if len(whole) > 3:
        whole = f"{int(whole):,}".replace(",", ".")
    return f"{sign}{whole},{frac}"
