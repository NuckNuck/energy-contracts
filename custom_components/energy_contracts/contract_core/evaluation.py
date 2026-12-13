"""Rechnung eines Vertrags: Kosten im Abrechnungszeitraum, Abschläge, erwarteter Saldo, deckender Abschlag.

Alle Zeitpunkte sind lokale Zeit ohne Zeitzone. Der Zähler kommt als Stundenwerte `(Stundenbeginn, kWh)`.
Was nicht berechenbar ist, bleibt None; der Grund steht als englischer Code in `Evaluation.missing`.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from .keys import (BASIS_FORECAST_SENSOR, BASIS_PREVIOUS_PERIOD, BASIS_PREVIOUS_YEAR, BILLED_BY_SEPARATE,
                   BILLED_BY_SUPPLIER, BILLED_BY_UNKNOWN, DAYS_PER_YEAR, GAP_SINGLE_PRICE, GAP_TIME_PROPORTIONAL)
from .model import Contract
from .period import add_years, billing_period, due_schedule, previous_period
from .pricing import active_fees, fixed_eur_year_at, price_at

Hours = Sequence[tuple[datetime, float]]

MISSING_PERIOD_NOT_STARTED = "billing_start_in_future"
MISSING_NO_STATISTICS = "no_statistics"
MISSING_STATISTICS_LATE = "statistics_start_after_period_start"
MISSING_NO_PRICE = "no_price"
MISSING_NO_ADVANCE = "no_advance"
MISSING_NO_FORECAST_BASIS = "no_forecast_basis"
MISSING_NO_CURRENT_PRICE = "no_current_price"
# Warnung, keine Sperre: Der Wert ist berechnet, enthält aber Gebühren unbekannten Abrechnungswegs nicht.
MISSING_FEE_BILLING_UNKNOWN = "fee_billing_unknown"
MISSING_METER_READING_INCONSISTENT = "meter_reading_inconsistent"
MISSING_FORECAST_UNIT = "forecast_unit_unsupported"
# Prognose-Sensor eingetragen, aber ohne brauchbaren Zustand (fehlt, nicht numerisch, negativ)
MISSING_FORECAST_UNAVAILABLE = "forecast_unavailable"

KEY_COST = "cost"
KEY_ADVANCES = "advances"
KEY_BALANCE = "balance"
KEY_COVERING = "covering"


@dataclass
class Evaluation:
    """Ergebnis einer Rechnung; nicht berechenbare Werte sind None."""

    period_start: date | None = None
    period_end: date | None = None
    consumed_kwh: float | None = None
    energy_eur: float | None = None
    fixed_eur: float | None = None
    one_offs_eur: float | None = None
    separate_eur: float | None = None
    unknown_eur: float | None = None
    unassigned_fees_eur: float | None = None
    cost_eur: float | None = None
    gap_kwh: float | None = None
    gap_split: str | None = None
    gap_eur: float | None = None
    due_dates: list[tuple[date, float | None]] = field(default_factory=list)
    advances_paid_eur: float | None = None
    advances_paid_count: int = 0
    advances_total_eur: float | None = None
    remaining_kwh: float | None = None
    remaining_basis: str | None = None
    remaining_energy_eur: float | None = None
    expected_cost_eur: float | None = None
    balance_eur: float | None = None
    covering_advance_eur: float | None = None
    covering_kwh: float | None = None
    covering_basis: str | None = None
    missing: dict[str, list[str]] = field(default_factory=dict)


def _midnight(day: date) -> datetime:
    return datetime.combine(day, time())


def _days(start: date, end: date) -> list[date]:
    return [start + timedelta(days=i) for i in range((end - start).days)]


def _fixed_cost(contract: Contract, start: date, end: date, billed_by: str | None = None) -> float | None:
    """Feste Kosten der Tage `[start, end)` tagesanteilig (€/Jahr ÷ 365); None, wenn ein Tag keinen Preis hat."""
    total = 0.0
    for day in _days(start, end):
        yearly = fixed_eur_year_at(contract, day, billed_by)
        if yearly is None:
            return None
        total += yearly / DAYS_PER_YEAR
    return total


def _energy_cost(contract: Contract, hours: Hours, shift_years: int = 0) -> float | None:
    """Arbeitskosten der Stundenwerte; der Preis gilt zum (ggf. um `shift_years` verschobenen) Stundenbeginn."""
    total = 0.0
    for start, kwh in hours:
        price = price_at(contract.prices, (add_years(start, shift_years) if shift_years else start).date())
        if price is None:
            return None
        total += kwh * price.energy_price_eur_kwh
    return total


def _sum(values: Sequence[float | None]) -> float | None:
    return None if any(v is None for v in values) else sum(v for v in values if v is not None)


def _add_missing(result: Evaluation, key: str, *codes: str) -> None:
    for code in codes:
        if code not in result.missing.setdefault(key, []):
            result.missing[key].append(code)


def _gap_cost(contract: Contract, start: date, first_hour: datetime, kwh: float) -> tuple[float | None, str | None]:
    """Kosten des Verbrauchs `kwh` in der Lücke `[start 00:00, first_hour)`.

    Gilt in der Lücke durchgehend ein Preis-Eintrag, ist es `kwh × Preis` (`single_price`). Wechselt der Preis, wird
    der Verbrauch gleichmäßig auf die Stunden der Lücke verteilt und je Stunde mit dem Preis des Tages bewertet
    (`time_proportional`), ohne jahreszeitliche Gewichtung wie in § 12 Abs. 2 StromGVV. Ohne Preis an einem Tag der
    Lücke ist das Ergebnis None.
    """
    weights: list[tuple[float, int]] = []  # (Preis €/kWh, Stunden)
    entries = set()
    for day in _days(start, first_hour.date() + timedelta(days=1)):
        hours_in_day = first_hour.hour if day == first_hour.date() else 24
        if hours_in_day == 0:
            continue
        entry = price_at(contract.prices, day)
        if entry is None:
            return None, None
        entries.add(entry)
        weights.append((entry.energy_price_eur_kwh, hours_in_day))
    if len(entries) == 1:
        return kwh * weights[0][0], GAP_SINGLE_PRICE
    total_hours = sum(h for _, h in weights)
    return sum(kwh * h / total_hours * p for p, h in weights), GAP_TIME_PROPORTIONAL


def _resolve_gap(contract: Contract, result: Evaluation, start: date, first_hour: datetime,
                 first_hour_meter: float | None) -> bool:
    """Verbrauch zwischen Zeitraumbeginn und erster Statistikstunde aus einem Zählerstand am Zeitraumbeginn.

    Nur ein Zählerstand genau am Zeitraumbeginn zählt; ein früherer enthielte Verbrauch vor dem Zeitraum.
    Gibt True zurück, wenn die Lücke berechnet ist (Ergebnis in `gap_kwh`, `gap_split`, `gap_eur`).
    """
    reading = next((m for m in contract.meter_readings if m.date == start), None)
    if reading is None or first_hour_meter is None:
        _add_missing(result, KEY_COST, MISSING_STATISTICS_LATE)
        return False
    kwh = first_hour_meter - reading.value
    if kwh < 0:
        _add_missing(result, KEY_COST, MISSING_METER_READING_INCONSISTENT)
        return False
    result.gap_kwh = kwh
    result.gap_eur, result.gap_split = _gap_cost(contract, start, first_hour, kwh)
    return True


def evaluate(contract: Contract, now: datetime, hours: Hours, forecast_kwh: float | None = None,
             first_hour_meter: float | None = None, forecast_issue: str | None = None) -> Evaluation:
    """Rechnet den laufenden Abrechnungszeitraum zum Zeitpunkt `now`.

    `hours` enthält die Stundenwerte des Zählers (`change` der Langzeitstatistik); Stunden ab der laufenden Stunde
    zählen nicht. `forecast_kwh` ist der erwartete Verbrauch von `now` bis zum Zeitraumende (None: nicht vorhanden).
    Kosten „bisher“ umfassen die Stunden vor der laufenden Stunde, feste Kosten für die Tage vor heute und Einmalbeträge
    bis heute. Die Resttage (heute bis Zeitraumende) tragen die festen Kosten und den erwarteten Restverbrauch.

    Beginnt die Statistik nach dem Zeitraumbeginn, füllt ein Zählerstand genau am Zeitraumbeginn die Lücke:
    Verbrauch der Lücke = `first_hour_meter` (Zählerstand zu Beginn der ersten Statistikstunde) − Zählerstand.
    `forecast_issue` ist ein Code, der den Prognose-Sensor als unbrauchbar kennzeichnet (landet in `missing` von
    Saldo und deckendem Abschlag).
    """
    today = now.date()
    period = billing_period(contract.billing_start, contract.billing_months, today)
    result = Evaluation()
    if period is None:
        for key in (KEY_COST, KEY_ADVANCES, KEY_BALANCE, KEY_COVERING):
            result.missing[key] = [MISSING_PERIOD_NOT_STARTED]
        return result
    start, end = period
    result.period_start, result.period_end = start, end
    start_dt, end_dt = _midnight(start), _midnight(end)
    floor_now = now.replace(minute=0, second=0, microsecond=0)
    first_hour = min((s for s, _ in hours), default=None)

    past = [(s, k) for s, k in hours if start_dt <= s < floor_now]
    result.consumed_kwh = sum(k for _, k in past)
    stats_ok = first_hour is not None and first_hour <= start_dt
    if first_hour is None:
        _add_missing(result, KEY_COST, MISSING_NO_STATISTICS)
    elif not stats_ok:
        stats_ok = _resolve_gap(contract, result, start, first_hour, first_hour_meter)
    if result.gap_kwh is not None:
        result.consumed_kwh += result.gap_kwh
    _evaluate_cost(contract, result, today, past)
    _evaluate_advances(contract, result, today)
    _evaluate_remaining(contract, result, today, floor_now, end_dt, hours, first_hour, forecast_kwh)
    _evaluate_balance(contract, result, today)
    _evaluate_covering(contract, result, today, hours, first_hour, stats_ok)
    if forecast_issue is not None:
        for key in (KEY_BALANCE, KEY_COVERING):
            _add_missing(result, key, forecast_issue)
    _flag_unassigned_fees(contract, result)
    return result


def _flag_unassigned_fees(contract: Contract, result: Evaluation) -> None:
    """Gebühren unbekannten Abrechnungswegs stehen nicht in Saldo und deckendem Abschlag: Betrag und Warncode."""
    assert result.period_start is not None and result.period_end is not None
    if not any(f.billed_by == BILLED_BY_UNKNOWN for d in _days(result.period_start, result.period_end)
               for f in active_fees(contract.fees, d)):
        return
    result.unassigned_fees_eur = _fixed_cost(contract, result.period_start, result.period_end, BILLED_BY_UNKNOWN)
    for key in (KEY_BALANCE, KEY_COVERING):
        _add_missing(result, key, MISSING_FEE_BILLING_UNKNOWN)


def _evaluate_cost(contract: Contract, result: Evaluation, today: date, past: Hours) -> None:
    assert result.period_start is not None
    result.energy_eur = _energy_cost(contract, past)
    if result.energy_eur is not None and result.gap_kwh is not None:
        result.energy_eur = None if result.gap_eur is None else result.energy_eur + result.gap_eur
    result.fixed_eur = _fixed_cost(contract, result.period_start, today)
    result.separate_eur = _fixed_cost(contract, result.period_start, today, BILLED_BY_SEPARATE)
    result.unknown_eur = _fixed_cost(contract, result.period_start, today, BILLED_BY_UNKNOWN)
    result.one_offs_eur = sum(o.amount for o in contract.one_offs if result.period_start <= o.date <= today)
    if result.energy_eur is None or result.fixed_eur is None:
        _add_missing(result, KEY_COST, MISSING_NO_PRICE)
    if not result.missing.get(KEY_COST):
        assert result.energy_eur is not None and result.fixed_eur is not None
        result.cost_eur = result.energy_eur + result.fixed_eur + result.one_offs_eur


def _evaluate_advances(contract: Contract, result: Evaluation, today: date) -> None:
    assert result.period_start is not None and result.period_end is not None
    result.due_dates = due_schedule(contract, result.period_start, result.period_end)
    paid = [amount for day, amount in result.due_dates if day <= today]
    result.advances_paid_eur = _sum(paid)
    result.advances_paid_count = len(paid)
    result.advances_total_eur = _sum([amount for _, amount in result.due_dates])
    if result.advances_paid_eur is None:
        _add_missing(result, KEY_ADVANCES, MISSING_NO_ADVANCE)


def _evaluate_remaining(contract: Contract, result: Evaluation, today: date, floor_now: datetime, end_dt: datetime,
                        hours: Hours, first_hour: datetime | None, forecast_kwh: float | None) -> None:
    """Restverbrauch und seine Kosten: Prognose-Sensor, sonst gleicher Zeitraum des Vorjahres, sonst nichts."""
    end = end_dt.date()
    rest_days = _days(today, end)
    if forecast_kwh is not None:
        result.remaining_basis = BASIS_FORECAST_SENSOR
        result.remaining_kwh = forecast_kwh
        per_day = forecast_kwh / len(rest_days)
        prices = [price_at(contract.prices, d) for d in rest_days]
        result.remaining_energy_eur = (None if any(p is None for p in prices)
                                       else sum(per_day * p.energy_price_eur_kwh for p in prices if p))
        return
    low, high = add_years(floor_now, -1), add_years(end_dt, -1)
    if first_hour is not None and first_hour <= low:
        rest = [(s, k) for s, k in hours if low <= s < high]
        result.remaining_basis = BASIS_PREVIOUS_YEAR
        result.remaining_kwh = sum(k for _, k in rest)
        result.remaining_energy_eur = _energy_cost(contract, rest, shift_years=1)
        return
    _add_missing(result, KEY_BALANCE, MISSING_NO_FORECAST_BASIS)


def _evaluate_balance(contract: Contract, result: Evaluation, today: date) -> None:
    """Erwarteter Saldo am Zeitraumende über die Posten des Lieferanten (ohne `separate`-Gebühren)."""
    assert result.period_start is not None and result.period_end is not None
    for code in result.missing.get(KEY_COST, []):
        _add_missing(result, KEY_BALANCE, code)
    if result.advances_total_eur is None:
        _add_missing(result, KEY_BALANCE, MISSING_NO_ADVANCE)
    if result.remaining_basis is not None and result.remaining_energy_eur is None:
        _add_missing(result, KEY_BALANCE, MISSING_NO_PRICE)
    rest_fixed = _fixed_cost(contract, today, result.period_end, BILLED_BY_SUPPLIER)
    if rest_fixed is None:
        _add_missing(result, KEY_BALANCE, MISSING_NO_PRICE)
    if result.missing.get(KEY_BALANCE):
        return
    assert (result.cost_eur is not None and result.separate_eur is not None and result.remaining_energy_eur is not None
            and rest_fixed is not None and result.advances_total_eur is not None)
    future_one_offs = sum(o.amount for o in contract.one_offs if today < o.date < result.period_end)
    result.expected_cost_eur = (result.cost_eur - result.separate_eur - (result.unknown_eur or 0.0)
                                + result.remaining_energy_eur + rest_fixed + future_one_offs)
    result.balance_eur = result.expected_cost_eur - result.advances_total_eur


def _evaluate_covering(contract: Contract, result: Evaluation, today: date, hours: Hours,
                       first_hour: datetime | None, stats_ok: bool) -> None:
    """Abschlag, der den Verbrauch des Zeitraums deckt (Hinweis, ändert keinen Abschlag)."""
    assert result.period_start is not None
    prev_start, prev_end = previous_period(result.period_start, contract.billing_months)
    if first_hour is not None and first_hour <= _midnight(prev_start):
        result.covering_kwh = sum(k for s, k in hours if _midnight(prev_start) <= s < _midnight(prev_end))
        result.covering_basis = BASIS_PREVIOUS_PERIOD
    elif stats_ok and result.remaining_kwh is not None and result.consumed_kwh is not None:
        result.covering_kwh = result.consumed_kwh + result.remaining_kwh
        result.covering_basis = result.remaining_basis
    else:
        _add_missing(result, KEY_COVERING, MISSING_NO_FORECAST_BASIS)
    price = price_at(contract.prices, today)
    yearly_fixed = fixed_eur_year_at(contract, today, BILLED_BY_SUPPLIER)
    if price is None or yearly_fixed is None:
        _add_missing(result, KEY_COVERING, MISSING_NO_CURRENT_PRICE)
    if result.missing.get(KEY_COVERING):
        result.covering_kwh = result.covering_basis = None
        return
    assert result.covering_kwh is not None and yearly_fixed is not None and price is not None
    period_cost = result.covering_kwh * price.energy_price_eur_kwh + yearly_fixed * contract.billing_months / 12
    result.covering_advance_eur = period_cost / contract.advances_per_period
