"""Preise und feste Kosten zu einem Stichtag."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from .keys import BILLED_BY_SUPPLIER
from .model import Contract, FeeEntry, PriceEntry


def price_at(prices: Sequence[PriceEntry], day: date) -> PriceEntry | None:
    """Preis-Eintrag mit dem letzten Stichtag ≤ `day`; davor gibt es keinen (None), nie einen Ersatzwert."""
    found = None
    for entry in sorted(prices, key=lambda e: e.valid_from):
        if entry.valid_from <= day:
            found = entry
    return found


def active_fees(fees: Sequence[FeeEntry], day: date) -> list[FeeEntry]:
    """Je Bezeichnung der letzte Eintrag mit Stichtag ≤ `day`; Einträge mit Betrag 0 zählen nicht."""
    latest: dict[str, FeeEntry] = {}
    for entry in sorted(fees, key=lambda e: e.valid_from):
        if entry.valid_from <= day:
            latest[entry.label] = entry
    return [e for e in latest.values() if e.amount != 0]


def fees_eur_year_at(fees: Sequence[FeeEntry], day: date, billed_by: str | None = None) -> float:
    """Summe der gültigen Gebühren in €/Jahr, optional nur eines Abrechnungswegs."""
    return sum(e.amount_eur_year for e in active_fees(fees, day) if billed_by in (None, e.billed_by))


def fixed_eur_year_at(contract: Contract, day: date, billed_by: str | None = None) -> float | None:
    """Feste Kosten in €/Jahr: Grundpreis (läuft über den Lieferanten) plus Gebühren.

    Ohne Preis-Eintrag zu `day` ist der Grundpreis unbekannt: Ergebnis None. Die Auswahl eines anderen Abrechnungswegs
    als `supplier` (`separate`, `unknown`) enthält nur Gebühren und braucht keinen Preis-Eintrag.
    """
    fees = fees_eur_year_at(contract.fees, day, billed_by)
    if billed_by not in (None, BILLED_BY_SUPPLIER):
        return fees
    price = price_at(contract.prices, day)
    return None if price is None else price.base_fee_eur_year + fees


def price_schedule(contract: Contract) -> list[dict]:
    """Verlauf über die Vereinigung aller Stichtage von Preisen und Gebühren.

    `energy_price_eur_kwh` und `fixed_eur_year` (Grundpreis + alle Gebühren) sind None, solange noch kein Preis-Eintrag
    gilt.
    """
    days = sorted({e.valid_from for e in contract.prices} | {e.valid_from for e in contract.fees})
    schedule = []
    for day in days:
        price = price_at(contract.prices, day)
        schedule.append({"valid_from": day.isoformat(),
                         "energy_price_eur_kwh": None if price is None else price.energy_price_eur_kwh,
                         "fixed_eur_year": fixed_eur_year_at(contract, day)})
    return schedule

