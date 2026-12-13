"""Tests des Rechenkerns: Preise, Gebühren, Zeitraum, Fälligkeiten, Kosten, Saldo, deckender Abschlag."""

import unittest
from datetime import date, datetime

from contract_core import (Contract, active_fees, add_months, add_years, advance_at, billing_period, due_dates,
                           due_schedule, evaluate, fees_eur_year_at, fixed_eur_year_at, previous_period, price_at,
                           price_schedule)

from .helpers import BASE, at, contract, fee, hourly, price


class PricingTest(unittest.TestCase):
    def test_price_before_first_entry_is_unknown(self):
        c = contract()
        self.assertIsNone(price_at(c.prices, date(2026, 10, 8)))
        self.assertIsNone(fixed_eur_year_at(c, date(2026, 10, 8)))

    def test_price_is_last_entry_not_after_day(self):
        c = contract(prices=[price("2026-10-09", 30), price("2027-01-01", 35)])
        self.assertEqual(price_at(c.prices, date(2026, 12, 31)).energy_price, 30)
        self.assertEqual(price_at(c.prices, date(2027, 1, 1)).energy_price, 35)

    def test_unsorted_prices_are_sorted(self):
        c = contract(prices=[price("2027-01-01", 35), price("2026-10-09", 30)])
        self.assertEqual(price_at(c.prices, date(2026, 12, 1)).energy_price, 30)

    def test_unit_and_period_conversion(self):
        c = contract(prices=[price("2026-10-09", 0.3, 120, "eur_per_kwh", "year"), price("2027-01-01", 31.5, 10)])
        self.assertAlmostEqual(c.prices[0].energy_price_eur_kwh, 0.3)
        self.assertAlmostEqual(c.prices[0].base_fee_eur_year, 120)
        self.assertAlmostEqual(c.prices[1].energy_price_eur_kwh, 0.315)
        self.assertAlmostEqual(c.prices[1].base_fee_eur_year, 120)

    def test_unknown_unit_is_error(self):
        with self.assertRaises(ValueError):
            contract(prices=[price("2026-10-09", unit="gbp")])
        with self.assertRaises(ValueError):
            contract(fees=[fee("2026-10-09", "x", 1, billed_by="nobody")])

    def test_fee_valid_until_next_entry_with_same_label(self):
        c = contract(fees=[fee("2026-10-09", "meter", 20), fee("2027-01-01", "meter", 30),
                           fee("2026-12-01", "other", 5)])
        self.assertEqual({e.label: e.amount for e in active_fees(c.fees, date(2026, 12, 15))},
                         {"meter": 20, "other": 5})
        self.assertEqual({e.label: e.amount for e in active_fees(c.fees, date(2027, 1, 1))},
                         {"meter": 30, "other": 5})

    def test_fee_zero_ends_fee(self):
        c = contract(fees=[fee("2026-10-09", "meter", 20), fee("2027-01-01", "meter", 0)])
        self.assertEqual(fees_eur_year_at(c.fees, date(2027, 1, 1)), 0)
        self.assertEqual(fees_eur_year_at(c.fees, date(2026, 12, 31)), 20)

    def test_negative_fee_is_credit(self):
        c = contract(fees=[fee("2026-10-09", "14a", -10, "month")])
        self.assertAlmostEqual(fixed_eur_year_at(c, date(2026, 11, 1)), 120 - 120)

    def test_fees_by_billing_path(self):
        c = contract(fees=[fee("2026-10-09", "meter", 20, billed_by="separate"), fee("2026-10-09", "x", 5)])
        day = date(2026, 11, 1)
        self.assertAlmostEqual(fixed_eur_year_at(c, day), 120 + 25)
        self.assertAlmostEqual(fixed_eur_year_at(c, day, "supplier"), 125)
        self.assertAlmostEqual(fixed_eur_year_at(c, day, "separate"), 20)

    def test_separate_fees_need_no_price_entry(self):
        c = contract(fees=[fee("2026-10-01", "meter", 20, billed_by="separate")])
        self.assertEqual(fixed_eur_year_at(c, date(2026, 10, 5), "separate"), 20)

    def test_price_schedule_is_union_of_valid_from(self):
        c = contract(prices=[price("2026-10-09", 30, 10), price("2027-01-01", 35, 10)],
                     fees=[fee("2026-12-01", "meter", 20), fee("2026-09-01", "early", 6)])
        schedule = price_schedule(c)
        self.assertEqual([s["valid_from"] for s in schedule],
                         ["2026-09-01", "2026-10-09", "2026-12-01", "2027-01-01"])
        self.assertIsNone(schedule[0]["energy_price_eur_kwh"])
        self.assertIsNone(schedule[0]["fixed_eur_year"])
        self.assertAlmostEqual(schedule[1]["energy_price_eur_kwh"], 0.30)
        self.assertAlmostEqual(schedule[1]["fixed_eur_year"], 126)
        self.assertAlmostEqual(schedule[2]["fixed_eur_year"], 146)
        self.assertAlmostEqual(schedule[3]["energy_price_eur_kwh"], 0.35)


class PeriodTest(unittest.TestCase):
    def test_add_months_clamps_day(self):
        self.assertEqual(add_months(date(2026, 1, 31), 1), date(2026, 2, 28))
        self.assertEqual(add_months(date(2026, 11, 30), 3), date(2027, 2, 28))
        self.assertEqual(add_months(date(2026, 3, 15), -4), date(2025, 11, 15))

    def test_add_years_leap_day(self):
        self.assertEqual(add_years(datetime(2028, 2, 29, 5), 1), datetime(2029, 2, 28, 5))
        self.assertEqual(add_years(datetime(2026, 12, 13, 7), -1), datetime(2025, 12, 13, 7))

    def test_period_rolls(self):
        start = date(2026, 10, 9)
        self.assertIsNone(billing_period(start, 12, date(2026, 10, 8)))
        self.assertEqual(billing_period(start, 12, date(2026, 10, 9)), (date(2026, 10, 9), date(2027, 10, 9)))
        self.assertEqual(billing_period(start, 12, date(2027, 10, 8)), (date(2026, 10, 9), date(2027, 10, 9)))
        self.assertEqual(billing_period(start, 12, date(2027, 10, 9)), (date(2027, 10, 9), date(2028, 10, 9)))
        self.assertEqual(billing_period(start, 12, date(2030, 1, 1)), (date(2029, 10, 9), date(2030, 10, 9)))

    def test_period_shorter_than_year(self):
        self.assertEqual(billing_period(date(2026, 1, 31), 3, date(2026, 8, 1)), (date(2026, 7, 31), date(2026, 10, 31)))
        self.assertEqual(billing_period(date(2026, 1, 1), 1, date(2026, 3, 15)), (date(2026, 3, 1), date(2026, 4, 1)))

    def test_previous_period(self):
        self.assertEqual(previous_period(date(2026, 10, 9), 12), (date(2025, 10, 9), date(2026, 10, 9)))

    def test_due_dates_example(self):
        terms = due_dates(date(2026, 10, 9), date(2027, 10, 9), 12, 1)
        self.assertEqual(len(terms), 12)
        self.assertEqual(terms[0], date(2026, 11, 1))
        self.assertEqual(terms[-1], date(2027, 10, 1))

    def test_due_dates_advance_day_after_start_day(self):
        terms = due_dates(date(2026, 10, 9), date(2027, 10, 9), 12, 15)
        self.assertEqual(terms[0], date(2026, 10, 15))
        self.assertEqual(terms[-1], date(2027, 9, 15))

    def test_due_dates_start_on_advance_day(self):
        terms = due_dates(date(2026, 10, 1), date(2027, 10, 1), 12, 1)
        self.assertEqual((terms[0], terms[-1]), (date(2026, 10, 1), date(2027, 9, 1)))

    def test_eleven_advances(self):
        terms = due_dates(date(2026, 10, 9), date(2027, 10, 9), 11, 1)
        self.assertEqual(len(terms), 11)
        self.assertEqual(terms[-1], date(2027, 9, 1))

    def test_terms_after_period_end_are_dropped(self):
        terms = due_dates(date(2026, 10, 9), date(2027, 1, 9), 12, 1)
        self.assertEqual(terms, [date(2026, 11, 1), date(2026, 12, 1), date(2027, 1, 1)])

    def test_example_total_is_2160(self):
        c = contract()
        schedule = due_schedule(c, date(2026, 10, 9), date(2027, 10, 9))
        self.assertEqual(sum(a for _, a in schedule), 2160)

    def test_advance_valid_from_inside_period(self):
        c = contract(advances=[{"valid_from": "2026-11-01", "amount": 180.0},
                               {"valid_from": "2027-03-01", "amount": 200.0}])
        amounts = [a for _, a in due_schedule(c, date(2026, 10, 9), date(2027, 10, 9))]
        self.assertEqual(amounts, [180.0] * 4 + [200.0] * 8)

    def test_advance_without_entry_has_no_amount(self):
        c = contract(advances=[{"valid_from": "2026-12-01", "amount": 100.0}])
        schedule = due_schedule(c, date(2026, 10, 9), date(2027, 10, 9))
        self.assertIsNone(schedule[0][1])
        self.assertEqual(schedule[1][1], 100.0)
        self.assertIsNone(advance_at(c.advances, date(2026, 11, 30)))


NOW = datetime(2026, 12, 13, 10, 30)


def stats(start: str, end: str, kwh: float = 1.0):
    return hourly(at(start), at(end), kwh)


class EvaluationTest(unittest.TestCase):
    def test_period_not_started(self):
        r = evaluate(contract(), datetime(2026, 10, 1), [])
        self.assertIsNone(r.cost_eur)
        self.assertEqual(r.missing["cost"], ["billing_start_in_future"])
        self.assertEqual(set(r.missing), {"cost", "advances", "balance", "covering"})

    def test_cost_to_date_breakdown(self):
        # 2026-10-09 .. 2026-12-13 10:00 (ohne laufende Stunde), 1 kWh je Stunde zu 0,30 €
        hours = stats("2026-10-09", "2026-12-13", 1.0) + hourly(at("2026-12-13"), NOW.replace(minute=0), 1.0)
        c = contract(fees=[fee("2026-10-09", "meter", 36.5, billed_by="separate")],
                     one_offs=[{"date": "2026-11-15", "label": "bonus", "amount": -50.0},
                               {"date": "2027-01-15", "label": "later", "amount": -20.0}])
        r = evaluate(c, NOW, hours)
        n_hours = 65 * 24 + 10
        days = 65
        self.assertAlmostEqual(r.consumed_kwh, n_hours)
        self.assertAlmostEqual(r.energy_eur, n_hours * 0.30)
        self.assertAlmostEqual(r.fixed_eur, days * (120 + 36.5) / 365)
        self.assertAlmostEqual(r.separate_eur, days * 36.5 / 365)
        self.assertAlmostEqual(r.one_offs_eur, -50)
        self.assertAlmostEqual(r.cost_eur, r.energy_eur + r.fixed_eur - 50)
        self.assertNotIn("cost", r.missing)

    def test_price_change_mid_period_is_hour_exact(self):
        c = contract(prices=[price("2026-10-09", 30), price("2026-11-01", 40)])
        hours = [(at("2026-10-31", 23), 1.0), (at("2026-11-01", 0), 1.0)] + stats("2026-10-09", "2026-10-31")
        r = evaluate(c, datetime(2026, 11, 2, 12), hours)
        self.assertAlmostEqual(r.energy_eur, 22 * 24 * 0.30 + 0.30 + 0.40)

    def test_hours_from_current_hour_do_not_count(self):
        hours = stats("2026-10-09", "2026-12-14")
        r = evaluate(contract(), NOW, hours)
        self.assertAlmostEqual(r.consumed_kwh, 65 * 24 + 10)

    def test_no_statistics(self):
        r = evaluate(contract(), NOW, [])
        self.assertIsNone(r.cost_eur)
        self.assertEqual(r.missing["cost"], ["no_statistics"])

    def test_statistics_start_after_period_start(self):
        r = evaluate(contract(), NOW, stats("2026-11-01", "2026-12-13"))
        self.assertIsNone(r.cost_eur)
        self.assertEqual(r.missing["cost"], ["statistics_start_after_period_start"])

    def test_no_price_at_period_start(self):
        c = contract(prices=[price("2026-11-01")])
        r = evaluate(c, NOW, stats("2026-10-09", "2026-12-13"))
        self.assertIsNone(r.cost_eur)
        self.assertIn("no_price", r.missing["cost"])

    def test_advances_paid(self):
        r = evaluate(contract(), NOW, stats("2026-10-09", "2026-12-13"))
        self.assertEqual(r.advances_paid_count, 2)
        self.assertEqual(r.advances_paid_eur, 360)
        self.assertEqual(r.advances_total_eur, 2160)

    def test_advances_missing_amount(self):
        c = contract(advances=[{"valid_from": "2026-12-01", "amount": 100.0}])
        r = evaluate(c, NOW, [])
        self.assertIsNone(r.advances_paid_eur)
        self.assertEqual(r.missing["advances"], ["no_advance"])
        self.assertIsNone(r.advances_total_eur)

    def test_balance_with_forecast_sensor(self):
        c = contract(fees=[fee("2026-10-09", "meter", 36.5, billed_by="separate")])
        hours = stats("2026-10-09", "2026-12-13") + hourly(at("2026-12-13"), NOW.replace(minute=0), 1.0)
        r = evaluate(c, NOW, hours, forecast_kwh=2000.0)
        self.assertEqual(r.remaining_basis, "forecast_sensor")
        rest_days = (date(2027, 10, 9) - date(2026, 12, 13)).days
        expected = (r.cost_eur - r.separate_eur) + 2000 * 0.30 + rest_days * 120 / 365
        self.assertAlmostEqual(r.expected_cost_eur, expected)
        self.assertAlmostEqual(r.balance_eur, expected - 2160)
        self.assertNotIn("balance", r.missing)

    def test_balance_forecast_uses_price_per_day(self):
        c = contract(prices=[price("2026-10-09", 30, 0), price("2027-01-01", 40, 0)])
        hours = stats("2026-10-09", "2026-12-13") + hourly(at("2026-12-13"), NOW.replace(minute=0), 0.0)
        r = evaluate(c, NOW, hours, forecast_kwh=300.0)
        days_old = (date(2027, 1, 1) - date(2026, 12, 13)).days
        total = (date(2027, 10, 9) - date(2026, 12, 13)).days
        self.assertAlmostEqual(r.remaining_energy_eur, 300 / total * (days_old * 0.30 + (total - days_old) * 0.40))

    def test_balance_future_one_off_counts_separate_does_not(self):
        base = contract(fees=[fee("2026-10-09", "meter", 36.5, billed_by="separate")])
        hours = stats("2026-10-09", "2026-12-13") + hourly(at("2026-12-13"), NOW.replace(minute=0), 1.0)
        plain = evaluate(base, NOW, hours, forecast_kwh=100.0)
        with_bonus = evaluate(contract(fees=[fee("2026-10-09", "meter", 36.5, billed_by="separate")],
                                       one_offs=[{"date": "2027-03-01", "label": "bonus", "amount": -40.0}]),
                              NOW, hours, forecast_kwh=100.0)
        self.assertAlmostEqual(with_bonus.balance_eur, plain.balance_eur - 40)
        nofee = evaluate(contract(), NOW, hours, forecast_kwh=100.0)
        self.assertAlmostEqual(nofee.balance_eur, plain.balance_eur)

    def test_balance_previous_year_basis(self):
        # Statistik ab 2025-12-01, Vorjahreszeitraum liegt vollständig darin
        c = contract(billing_start="2025-10-09", advances=[{"valid_from": "2025-11-01", "amount": 180.0}],
                     prices=[price("2025-10-09", 30, 0)])
        now = datetime(2026, 11, 20, 8)
        hours = stats("2025-10-09", "2026-11-20", 2.0)
        r = evaluate(c, now, hours)
        self.assertEqual(r.remaining_basis, "previous_year")
        self.assertEqual(r.period_start, date(2026, 10, 9))
        n = (datetime(2027, 10, 9) - datetime(2026, 11, 20, 8)).total_seconds() / 3600
        self.assertAlmostEqual(r.remaining_kwh, 2.0 * n)
        self.assertAlmostEqual(r.remaining_energy_eur, 2.0 * n * 0.30)
        self.assertIsNotNone(r.balance_eur)

    def test_balance_previous_year_needs_full_coverage(self):
        r = evaluate(contract(), NOW, stats("2026-10-09", "2026-12-13"))
        self.assertIsNone(r.balance_eur)
        self.assertIsNone(r.remaining_basis)
        self.assertEqual(r.missing["balance"], ["no_forecast_basis"])

    def test_forecast_sensor_wins_over_previous_year(self):
        c = contract(billing_start="2025-10-09", prices=[price("2025-10-09", 30, 0)],
                     advances=[{"valid_from": "2025-11-01", "amount": 180.0}])
        r = evaluate(c, datetime(2026, 11, 20, 8), stats("2025-10-09", "2026-11-20"), forecast_kwh=5.0)
        self.assertEqual(r.remaining_basis, "forecast_sensor")
        self.assertEqual(r.remaining_kwh, 5.0)

    def test_balance_missing_advance(self):
        c = contract(advances=[])
        r = evaluate(c, NOW, stats("2026-10-09", "2026-12-13"), forecast_kwh=10.0)
        self.assertIsNone(r.balance_eur)
        self.assertIn("no_advance", r.missing["balance"])

    def test_covering_advance_previous_period(self):
        c = contract(billing_start="2025-10-09", prices=[price("2025-10-09", 30, 12, period="year")],
                     advances=[{"valid_from": "2025-11-01", "amount": 180.0}])
        hours = stats("2025-10-09", "2026-11-20", 1.0)
        r = evaluate(c, datetime(2026, 11, 20, 8), hours)
        self.assertEqual(r.covering_basis, "previous_period")
        self.assertAlmostEqual(r.covering_kwh, 365 * 24)
        self.assertAlmostEqual(r.covering_advance_eur, (365 * 24 * 0.30 + 12) / 12)

    def test_covering_advance_from_forecast(self):
        hours = stats("2026-10-09", "2026-12-13") + hourly(at("2026-12-13"), NOW.replace(minute=0), 1.0)
        r = evaluate(contract(), NOW, hours, forecast_kwh=4000.0)
        self.assertEqual(r.covering_basis, "forecast_sensor")
        self.assertAlmostEqual(r.covering_kwh, r.consumed_kwh + 4000)
        self.assertAlmostEqual(r.covering_advance_eur, (r.covering_kwh * 0.30 + 120) / 12)

    def test_covering_advance_excludes_separate_fees(self):
        c = contract(fees=[fee("2026-10-09", "meter", 60, billed_by="separate"), fee("2026-10-09", "x", 12)])
        r = evaluate(c, NOW, stats("2026-10-09", "2026-12-13"), forecast_kwh=0.0)
        self.assertAlmostEqual(r.covering_advance_eur, (r.consumed_kwh * 0.30 + 132) / 12)

    def test_covering_advance_without_basis(self):
        r = evaluate(contract(), NOW, stats("2026-10-09", "2026-12-13"))
        self.assertIsNone(r.covering_advance_eur)
        self.assertEqual(r.missing["covering"], ["no_forecast_basis"])

    def test_covering_advance_without_current_price(self):
        c = contract(prices=[price("2026-12-14")])
        r = evaluate(c, NOW, stats("2026-10-09", "2026-12-13"), forecast_kwh=1.0)
        self.assertIsNone(r.covering_advance_eur)
        self.assertIn("no_current_price", r.missing["covering"])


class UnknownFeeTest(unittest.TestCase):
    """Gebühren mit unbekanntem Abrechnungsweg: in den Kosten, nicht in Saldo und deckendem Abschlag, nie still."""

    HOURS = stats("2026-10-09", "2026-12-13") + hourly(at("2026-12-13"), NOW.replace(minute=0), 1.0)

    def setUp(self):
        self.plain = contract()
        self.unknown = contract(fees=[fee("2026-10-09", "meter", 73, billed_by="unknown")])

    def test_fixed_costs_split(self):
        day = date(2026, 11, 1)
        self.assertAlmostEqual(fixed_eur_year_at(self.unknown, day), 120 + 73)
        self.assertAlmostEqual(fixed_eur_year_at(self.unknown, day, "supplier"), 120)
        self.assertAlmostEqual(fixed_eur_year_at(self.unknown, day, "unknown"), 73)
        self.assertEqual(fixed_eur_year_at(self.unknown, date(2026, 10, 1), "unknown"), 0)

    def test_schedule_includes_unknown_fee(self):
        self.assertAlmostEqual(price_schedule(self.unknown)[0]["fixed_eur_year"], 193)

    def test_cost_includes_unknown_fee(self):
        a = evaluate(self.plain, NOW, self.HOURS, forecast_kwh=1000.0)
        b = evaluate(self.unknown, NOW, self.HOURS, forecast_kwh=1000.0)
        self.assertAlmostEqual(b.unknown_eur, 65 * 73 / 365)
        self.assertAlmostEqual(b.separate_eur, 0)
        self.assertAlmostEqual(b.fixed_eur, a.fixed_eur + 65 * 73 / 365)
        self.assertAlmostEqual(b.cost_eur, a.cost_eur + 65 * 73 / 365)

    def test_balance_and_covering_exclude_unknown_fee_but_flag_it(self):
        a = evaluate(self.plain, NOW, self.HOURS, forecast_kwh=1000.0)
        b = evaluate(self.unknown, NOW, self.HOURS, forecast_kwh=1000.0)
        self.assertAlmostEqual(b.balance_eur, a.balance_eur)
        self.assertAlmostEqual(b.covering_advance_eur, a.covering_advance_eur)
        self.assertAlmostEqual(b.unassigned_fees_eur, 73 * 365 / 365)
        self.assertEqual(b.missing["balance"], ["fee_billing_unknown"])
        self.assertEqual(b.missing["covering"], ["fee_billing_unknown"])
        self.assertIsNone(a.unassigned_fees_eur)
        self.assertNotIn("balance", a.missing)

    def test_flag_added_even_when_value_is_not_computable(self):
        r = evaluate(self.unknown, NOW, stats("2026-10-09", "2026-12-13"))
        self.assertIsNone(r.balance_eur)
        self.assertEqual(r.missing["balance"], ["no_forecast_basis", "fee_billing_unknown"])

    def test_ended_unknown_fee_is_not_flagged(self):
        c = contract(fees=[fee("2026-09-01", "meter", 73, billed_by="unknown"), fee("2026-10-01", "meter", 0)])
        r = evaluate(c, NOW, self.HOURS, forecast_kwh=1000.0)
        self.assertNotIn("balance", r.missing)
        self.assertAlmostEqual(r.unknown_eur, 0)


class MeterGapTest(unittest.TestCase):
    """Statistik beginnt nach dem Zeitraumbeginn: Ein Zählerstand am Zeitraumbeginn füllt die Lücke."""

    FIRST = at("2026-11-01")

    def hours(self):
        return stats("2026-11-01", "2026-12-13") + hourly(at("2026-12-13"), NOW.replace(minute=0), 1.0)

    def run_gap(self, c=None, first=None, reading_value=1000.0, first_meter=1500.0, forecast=None, hours=None):
        c = c or contract(meter_readings=[{"date": "2026-10-09", "value": reading_value}])
        hours = hours if hours is not None else self.hours()
        if first is not None:
            hours = [(s, k) for s, k in hours if s >= first]
        return evaluate(c, NOW, hours, forecast, first_meter)

    def test_single_price(self):
        r = self.run_gap()
        self.assertEqual(r.gap_kwh, 500)
        self.assertEqual(r.gap_split, "single_price")
        n = 42 * 24 + 10
        self.assertAlmostEqual(r.consumed_kwh, 500 + n)
        self.assertAlmostEqual(r.energy_eur, (500 + n) * 0.30)
        self.assertIsNotNone(r.cost_eur)
        self.assertNotIn("cost", r.missing)

    def test_price_change_in_gap_is_time_proportional(self):
        c = contract(prices=[price("2026-10-09", 30), price("2026-10-20", 40)],
                     meter_readings=[{"date": "2026-10-09", "value": 1000.0}])
        r = self.run_gap(c, first_meter=1230.0)
        self.assertEqual(r.gap_split, "time_proportional")
        # Lücke 09.10. bis 31.10. = 23 Tage: 11 Tage zu 0,30 und 12 Tage zu 0,40
        gap_cost = 230 / 23 * (11 * 0.30 + 12 * 0.40)
        n = 42 * 24 + 10
        self.assertAlmostEqual(r.energy_eur, gap_cost + n * 0.40)

    def test_gap_ending_mid_day_counts_partial_day(self):
        c = contract(prices=[price("2026-10-09", 30), price("2026-10-10", 40)],
                     meter_readings=[{"date": "2026-10-09", "value": 0.0}])
        hours = [(h, 0.0) for h, _ in hourly(at("2026-10-10", 6), at("2026-10-10", 8))]
        r = evaluate(c, datetime(2026, 10, 10, 8, 30), hours, None, 30.0)
        self.assertEqual(r.gap_split, "time_proportional")
        # 24 Stunden zu 0,30 und 6 Stunden zu 0,40, 30 kWh gleichmäßig auf 30 Stunden
        self.assertAlmostEqual(r.energy_eur, 24 * 0.30 + 6 * 0.40)

    def test_reading_before_period_start_does_not_count(self):
        c = contract(meter_readings=[{"date": "2026-10-01", "value": 1000.0}])
        r = self.run_gap(c)
        self.assertIsNone(r.cost_eur)
        self.assertIsNone(r.gap_kwh)
        self.assertEqual(r.missing["cost"], ["statistics_start_after_period_start"])
        self.assertEqual(r.missing["covering"], ["no_forecast_basis"])

    def test_without_reading_stays_missing(self):
        r = self.run_gap(contract())
        self.assertEqual(r.missing["cost"], ["statistics_start_after_period_start"])

    def test_without_meter_state_stays_missing(self):
        r = self.run_gap(first_meter=None)
        self.assertEqual(r.missing["cost"], ["statistics_start_after_period_start"])

    def test_negative_gap_is_inconsistent(self):
        r = self.run_gap(reading_value=2000.0)
        self.assertIsNone(r.cost_eur)
        self.assertIsNone(r.gap_kwh)
        self.assertEqual(r.missing["cost"], ["meter_reading_inconsistent"])
        self.assertEqual(r.missing["balance"], ["no_forecast_basis", "meter_reading_inconsistent"])

    def test_gap_without_price_is_missing(self):
        c = contract(prices=[price("2026-10-15")], meter_readings=[{"date": "2026-10-09", "value": 1000.0}])
        r = self.run_gap(c)
        self.assertIsNone(r.cost_eur)
        self.assertIn("no_price", r.missing["cost"])

    def test_gap_counts_for_following_calculations(self):
        r = self.run_gap(forecast=2000.0)
        n = 42 * 24 + 10
        self.assertEqual(r.covering_basis, "forecast_sensor")
        self.assertAlmostEqual(r.covering_kwh, 500 + n + 2000)
        self.assertIsNotNone(r.balance_eur)

    def test_zero_gap_is_valid(self):
        r = self.run_gap(first_meter=1000.0)
        self.assertEqual(r.gap_kwh, 0)
        self.assertIsNotNone(r.cost_eur)

    def test_forecast_issue_is_reported_not_silent(self):
        r = evaluate(contract(), NOW, stats("2026-10-09", "2026-12-13"), None, None, "forecast_unit_unsupported")
        self.assertEqual(r.missing["balance"], ["no_forecast_basis", "forecast_unit_unsupported"])
        self.assertEqual(r.missing["covering"], ["no_forecast_basis", "forecast_unit_unsupported"])

    def test_meter_readings_are_optional_in_data_and_sorted(self):
        self.assertEqual(contract().meter_readings, ())
        c = contract(meter_readings=[{"date": "2027-01-01", "value": 2.0}, {"date": "2026-10-09", "value": 1.0}])
        self.assertEqual([m.value for m in c.meter_readings], [1.0, 2.0])


if __name__ == "__main__":
    unittest.main()
