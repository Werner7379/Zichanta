"""德银 PDF 解析单元测试。"""

from decimal import Decimal

from app.services.deutsche_bank_pdf_parser import (
    _attach_running_balance,
    _parse_german_amount,
    _parse_kontoauszug_text,
    _parse_umsaetze_text,
)


KONTOAUSZUG_SAMPLE = """
Kontoauszug
IBAN DE12 3456 7890 1234 5678 90
Alter Saldo 1.000,00

Buchung Valuta Vorgang Soll Haben
01.03.2024 01.03.2024 Gehalt Firma GmbH  2.500,00
02.03.2024 02.03.2024 SEPA Lastschrift Miete 850,00
03.03.2024 03.03.2024 Kartenzahlung REWE 45,67

Neuer Saldo 3.604,33
Seite 1 von 1
"""


UMSAETZE_SAMPLE = """
Umsätze Girokonto
Buchungstag Betrag Saldo
01.03.2024 -850,00 2.150,00
02.03.2024 2.500,00 4.650,00
"""


UMSAETZE_SAMPLE = """
Umsätze Girokonto
Buchungstag Betrag Saldo
01.03.2024 -850,00 2.150,00
02.03.2024 2.500,00 4.650,00
"""

FINANZUEBERSICHT_SAMPLE = """
Ihre Finanzübersicht
Gesamtsaldo 1.670,04 EUR
01.01.2025 bis 25.05.2026
Aktuelle Umsätze
PayPal Europe
Einkauf bei Shop A
-48,95 EUR
18.05.2026
Merchant GmbH
Salary April
3.109,10 EUR
04.05.2026
28.04.2026
Zinsen/Kosten
Gebühr mangels Kontodeckung
-0,68 EUR
"""


def test_parse_finanzuebersicht_text():
    from app.services.deutsche_bank_pdf_parser import (
        _extract_gesamtsaldo,
        _parse_finanzuebersicht_text,
    )

    rows = _parse_finanzuebersicht_text(FINANZUEBERSICHT_SAMPLE)
    assert len(rows) == 3
    assert rows[0]["Buchungstag"] == "18.05.2026"
    assert _parse_german_amount(rows[0]["Betrag"]) == Decimal("-48.95")
    assert rows[1]["Buchungstag"] == "04.05.2026"
    assert _parse_german_amount(rows[1]["Betrag"]) == Decimal("3109.10")
    assert rows[2]["Buchungstag"] == "28.04.2026"
    assert _extract_gesamtsaldo(FINANZUEBERSICHT_SAMPLE) == Decimal("1670.04")


def test_parse_german_amount():
    assert _parse_german_amount("1.234,56") == Decimal("1234.56")
    assert _parse_german_amount("- 75,00") == Decimal("-75.00")
    assert _parse_german_amount("850,00") == Decimal("850.00")


def test_parse_kontoauszug_text():
    rows = _parse_kontoauszug_text(KONTOAUSZUG_SAMPLE)
    assert len(rows) == 3
    assert rows[0]["Buchungstag"] == "01.03.2024"
    assert rows[1]["Verwendungszweck"].startswith("SEPA Lastschrift")
    assert _parse_german_amount(rows[1]["Betrag"]) == Decimal("-850.00")
    assert _parse_german_amount(rows[0]["Betrag"]) == Decimal("2500.00")


def test_parse_umsaetze_text():
    rows = _parse_umsaetze_text(UMSAETZE_SAMPLE)
    assert len(rows) == 2
    assert rows[0]["Saldo nach Buchung"] == "2.150,00"
    assert _parse_german_amount(rows[1]["Betrag"]) == Decimal("2500.00")


def test_attach_running_balance():
    rows = [
        {"Buchungstag": "01.03.2024", "Betrag": "2.500,00"},
        {"Buchungstag": "02.03.2024", "Betrag": "-850,00"},
    ]
    enriched = _attach_running_balance(rows, Decimal("1000.00"))
    assert enriched[0]["Saldo nach Buchung"] == "3.500,00"
    assert enriched[1]["Saldo nach Buchung"] == "2.650,00"
