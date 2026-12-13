"""Vertragsdaten als unveränderliche Werte, gelesen aus den Daten eines Untereintrags."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from .keys import (BILLED_BY, CONF_ADVANCE_DAY, CONF_ADVANCES, CONF_ADVANCES_PER_PERIOD, CONF_AMOUNT, CONF_BASE_FEE,
                   CONF_BASE_FEE_PERIOD, CONF_BILLED_BY, CONF_BILLING_MONTHS, CONF_BILLING_START, CONF_DATE,
                   CONF_ENERGY_PRICE, CONF_ENERGY_PRICE_UNIT, CONF_FEES, CONF_LABEL, CONF_METER_READINGS, CONF_ONE_OFFS,
                   CONF_PERIOD, CONF_PRICES, CONF_VALID_FROM, CONF_VALUE, PERIOD_FACTORS, PRICE_UNIT_FACTORS)


def parse_date(value: Any) -> date:
    """ISO-Datum (`JJJJ-MM-TT`) oder `date`; alles andere ist ein Fehler."""
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


@dataclass(frozen=True)
class PriceEntry:
    """Arbeits- und Grundpreis ab einem Stichtag, so wie im Vertrag eingetragen."""

    valid_from: date
    energy_price: float
    energy_price_unit: str
    base_fee: float
    base_fee_period: str

    @property
    def energy_price_eur_kwh(self) -> float:
        return self.energy_price * PRICE_UNIT_FACTORS[self.energy_price_unit]

    @property
    def base_fee_eur_year(self) -> float:
        return self.base_fee * PERIOD_FACTORS[self.base_fee_period]


@dataclass(frozen=True)
class FeeEntry:
    """Fester Betrag (z. B. Messstellenentgelt) ab einem Stichtag; Betrag 0 beendet die Gebühr."""

    valid_from: date
    label: str
    amount: float
    period: str
    billed_by: str

    @property
    def amount_eur_year(self) -> float:
        return self.amount * PERIOD_FACTORS[self.period]


@dataclass(frozen=True)
class AdvanceEntry:
    """Abschlag in € je Fälligkeit ab einem Stichtag."""

    valid_from: date
    amount: float


@dataclass(frozen=True)
class OneOff:
    """Einmaliger Betrag an einem Datum; negativ ist eine Gutschrift."""

    date: date
    label: str
    amount: float


@dataclass(frozen=True)
class MeterReading:
    """Zählerstand in kWh zu Beginn eines Tages (00:00), wie auf Rechnung, Vertragsbestätigung oder Ablesung."""

    date: date
    value: float


@dataclass(frozen=True)
class Contract:
    """Alle für die Rechnung nötigen Vertragsdaten; die Listen sind nach Stichtag sortiert."""

    billing_start: date
    billing_months: int
    advances_per_period: int
    advance_day: int
    prices: tuple[PriceEntry, ...]
    fees: tuple[FeeEntry, ...]
    advances: tuple[AdvanceEntry, ...]
    one_offs: tuple[OneOff, ...]
    meter_readings: tuple[MeterReading, ...] = ()

    @classmethod
    def from_data(cls, data: Mapping[str, Any]) -> Contract:
        """Liest die Daten eines Untereintrags; unbekannte Einheiten oder fehlende Schlüssel sind ein Fehler."""
        prices = [PriceEntry(parse_date(p[CONF_VALID_FROM]), float(p[CONF_ENERGY_PRICE]),
                             _checked(p[CONF_ENERGY_PRICE_UNIT], PRICE_UNIT_FACTORS), float(p[CONF_BASE_FEE]),
                             _checked(p[CONF_BASE_FEE_PERIOD], PERIOD_FACTORS)) for p in data[CONF_PRICES]]
        fees = [FeeEntry(parse_date(f[CONF_VALID_FROM]), str(f[CONF_LABEL]), float(f[CONF_AMOUNT]),
                         _checked(f[CONF_PERIOD], PERIOD_FACTORS), _checked(f[CONF_BILLED_BY], BILLED_BY))
                for f in data[CONF_FEES]]
        advances = [AdvanceEntry(parse_date(a[CONF_VALID_FROM]), float(a[CONF_AMOUNT])) for a in data[CONF_ADVANCES]]
        one_offs = [OneOff(parse_date(o[CONF_DATE]), str(o[CONF_LABEL]), float(o[CONF_AMOUNT]))
                    for o in data[CONF_ONE_OFFS]]
        readings = [MeterReading(parse_date(m[CONF_DATE]), float(m[CONF_VALUE]))
                    for m in data.get(CONF_METER_READINGS, [])]
        return cls(parse_date(data[CONF_BILLING_START]), int(data[CONF_BILLING_MONTHS]),
                   int(data[CONF_ADVANCES_PER_PERIOD]), int(data[CONF_ADVANCE_DAY]),
                   tuple(sorted(prices, key=lambda e: e.valid_from)),
                   tuple(sorted(fees, key=lambda e: (e.valid_from, e.label))),
                   tuple(sorted(advances, key=lambda e: e.valid_from)),
                   tuple(sorted(one_offs, key=lambda e: e.date)),
                   tuple(sorted(readings, key=lambda e: e.date)))


def _checked(value: str, allowed: Any) -> str:
    if value not in allowed:
        raise ValueError(f"unbekannter Wert {value!r}, erlaubt: {sorted(allowed)}")
    return value
