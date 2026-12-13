"""Abrechnungszeitraum und Abschlags-Fälligkeiten."""

from __future__ import annotations

import calendar
from datetime import date, datetime

from .model import AdvanceEntry, Contract


def add_months(day: date, months: int) -> date:
    """Datum um Monate verschoben; ein Tag, den der Zielmonat nicht hat, wird auf dessen letzten Tag gekürzt."""
    index = day.year * 12 + day.month - 1 + months
    year, month = divmod(index, 12)
    return date(year, month + 1, min(day.day, calendar.monthrange(year, month + 1)[1]))


def add_years(moment: datetime, years: int) -> datetime:
    """Zeitpunkt um Jahre verschoben; der 29. Februar wird im Zieljahr ohne Schalttag zum 28. Februar."""
    shifted = add_months(moment.date(), 12 * years)
    return moment.replace(year=shifted.year, month=shifted.month, day=shifted.day)


def billing_period(start: date, months: int, today: date) -> tuple[date, date] | None:
    """Laufender Abrechnungszeitraum `[Beginn, Ende)`: `start + k × months` mit größtem k, dessen Beginn ≤ heute ist.

    Liegt `start` nach `today`, gibt es keinen laufenden Zeitraum (None).
    """
    if today < start:
        return None
    k = ((today.year - start.year) * 12 + today.month - start.month) // months
    while add_months(start, (k + 1) * months) <= today:
        k += 1
    while add_months(start, k * months) > today:
        k -= 1
    return add_months(start, k * months), add_months(start, (k + 1) * months)


def previous_period(period_start: date, months: int) -> tuple[date, date]:
    """Der unmittelbar vor `period_start` endende Zeitraum gleicher Länge."""
    return add_months(period_start, -months), period_start


def due_dates(period_start: date, period_end: date, count: int, day: int) -> list[date]:
    """Fälligkeiten der Abschläge im Zeitraum.

    Termin i liegt im Monat `period_start + i Monate` am `day`. Liegt Termin 0 vor dem Zeitraumbeginn, rücken alle
    Termine um einen Monat; Termine ab dem Zeitraumende entfallen.
    """
    first_of_month = period_start.replace(day=1)
    shift = 1 if first_of_month.replace(day=day) < period_start else 0
    terms = [add_months(first_of_month, i + shift).replace(day=day) for i in range(count)]
    return [t for t in terms if t < period_end]


def advance_at(advances: tuple[AdvanceEntry, ...], day: date) -> AdvanceEntry | None:
    """Abschlag-Eintrag mit dem letzten Stichtag ≤ `day`; davor gibt es keinen."""
    found = None
    for entry in advances:
        if entry.valid_from <= day:
            found = entry
    return found


def due_schedule(contract: Contract, period_start: date, period_end: date) -> list[tuple[date, float | None]]:
    """Fälligkeiten mit ihrem Betrag; ohne gültigen Abschlags-Eintrag ist der Betrag None."""
    result = []
    for term in due_dates(period_start, period_end, contract.advances_per_period, contract.advance_day):
        entry = advance_at(contract.advances, term)
        result.append((term, entry.amount if entry else None))
    return result
