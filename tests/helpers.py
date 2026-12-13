"""Hilfen für die Kern-Tests: Verträge und Stundenwerte aufbauen."""

from datetime import date, datetime, timedelta

from contract_core import Contract

BASE = {
    "billing_start": "2026-10-09", "billing_months": 12, "advances_per_period": 12, "advance_day": 1,
    "prices": [{"valid_from": "2026-10-09", "energy_price": 30.0, "energy_price_unit": "ct_per_kwh",
                "base_fee": 10.0, "base_fee_period": "month"}],
    "fees": [], "advances": [{"valid_from": "2026-11-01", "amount": 180.0}], "one_offs": [],
}


def contract(**overrides) -> Contract:
    return Contract.from_data(BASE | overrides)


def price(valid_from: str, energy: float = 30.0, base: float = 10.0, unit: str = "ct_per_kwh",
          period: str = "month") -> dict:
    return {"valid_from": valid_from, "energy_price": energy, "energy_price_unit": unit, "base_fee": base,
            "base_fee_period": period}


def fee(valid_from: str, label: str, amount: float, period: str = "year", billed_by: str = "supplier") -> dict:
    return {"valid_from": valid_from, "label": label, "amount": amount, "period": period, "billed_by": billed_by}


def hourly(start: datetime, end: datetime, kwh: float = 1.0) -> list[tuple[datetime, float]]:
    """Stundenwerte `[start, end)` mit konstantem Wert."""
    out, moment = [], start
    while moment < end:
        out.append((moment, kwh))
        moment += timedelta(hours=1)
    return out


def at(day: str, hour: int = 0) -> datetime:
    d = date.fromisoformat(day)
    return datetime(d.year, d.month, d.day, hour)
