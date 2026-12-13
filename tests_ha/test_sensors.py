"""Contract-Tests der Sensoren.

Vertrag: Je Vertrag (Untereintrag) ein Gerät mit sieben Sensoren. `energy_price` trägt den Arbeitspreis in €/kWh und
die Attribute für andere Integrationen (`energy_type`, `price_schedule`, `fixed_eur_year`). Nicht berechenbare Werte
sind unbekannt, das Attribut `missing` nennt die Gründe als Codes. Kosten, Saldo und deckender Abschlag kommen aus der
Langzeitstatistik des Zählers.
"""

from datetime import datetime

import pytest
from homeassistant.const import STATE_UNKNOWN
from homeassistant.core import HomeAssistant

from .helpers import BERLIN, CONTRACT_DATA, METER, NOW, entity_id, import_meter, setup_entry, subentry


def state_of(hass: HomeAssistant, key: str):
    eid = entity_id(hass, f"c1_{key}")
    assert eid is not None, key
    return hass.states.get(eid)


async def test_price_sensor_state_and_contract_attributes(hass: HomeAssistant):
    data = CONTRACT_DATA | {"prices": [*CONTRACT_DATA["prices"],
                                       {"valid_from": "2027-01-01", "energy_price": 0.35,
                                        "energy_price_unit": "eur_per_kwh", "base_fee": 120, "base_fee_period": "year"}],
                            "price_guarantee_until": "2027-09-30"}
    await setup_entry(hass, [subentry(data)])
    state = state_of(hass, "energy_price")
    assert state.state == "0.3"
    assert state.attributes["unit_of_measurement"] == "€/kWh"
    assert state.attributes["energy_type"] == "electricity"
    assert state.attributes["fixed_eur_year"] == 156.5
    assert state.attributes["next_price"] == 0.35
    assert state.attributes["next_valid_from"] == "2027-01-01"
    assert state.attributes["price_guarantee_until"] == "2027-09-30"
    schedule = state.attributes["price_schedule"]
    assert [s["valid_from"] for s in schedule] == ["2026-10-09", "2027-01-01"]
    assert schedule[0] == {"valid_from": "2026-10-09", "energy_price_eur_kwh": 0.3, "fixed_eur_year": 156.5}
    assert schedule[1]["energy_price_eur_kwh"] == 0.35
    assert "missing" not in state.attributes


async def test_fixed_costs_and_advance_sensors(hass: HomeAssistant):
    await setup_entry(hass)
    fixed = state_of(hass, "fixed_costs")
    assert fixed.state == "156.5"
    assert fixed.attributes["by_supplier_eur_year"] == 120
    assert fixed.attributes["separate_eur_year"] == 36.5
    assert fixed.attributes["fees"] == [{"label": "meter", "amount_eur_year": 36.5, "billed_by": "separate"}]
    advance = state_of(hass, "advance")
    assert advance.state == "180.0"
    assert advance.attributes["device_class"] == "monetary"
    assert advance.attributes["unit_of_measurement"] == "EUR"
    assert advance.attributes["billing_start"] == "2026-10-09"
    assert advance.attributes["billing_end"] == "2027-10-09"
    assert advance.attributes["advances_per_period"] == 12
    assert len(advance.attributes["due_dates"]) == 12
    assert advance.attributes["due_dates"][0] == {"date": "2026-11-01", "amount": 180.0}
    assert advance.attributes["advance_schedule"] == [{"valid_from": "2026-11-01", "amount": 180.0}]
    assert advance.attributes["next_advance"] is None


async def test_costs_paid_advances_and_balance_with_previous_year(hass: HomeAssistant):
    data = CONTRACT_DATA | {"billing_start": "2025-10-09",
                            "prices": [{**CONTRACT_DATA["prices"][0], "valid_from": "2025-10-09"}],
                            "advances": [{"valid_from": "2025-11-01", "amount": 180.0}]}
    await import_meter(hass, datetime(2025, 10, 8, tzinfo=BERLIN), datetime(2026, 12, 13, 11, tzinfo=BERLIN), 1.0)
    freezer_now = NOW  # 2026-12-13 10:30; Zeitraum 2026-10-09 .. 2027-10-09
    await setup_entry(hass, [subentry(data)])
    cost = state_of(hass, "cost_billing_period")
    hours = 65 * 24 + 10
    expected_energy = round(hours * 0.30, 2)
    assert cost.attributes["energy_eur"] == expected_energy
    assert cost.attributes["fixed_eur"] == round(65 * 156.5 / 365, 2)
    assert cost.attributes["separate_eur"] == round(65 * 36.5 / 365, 2)
    assert cost.attributes["consumed_kwh"] == hours
    paid = state_of(hass, "advances_paid")
    assert paid.state == "360.0"
    assert paid.attributes["count"] == 2
    balance = state_of(hass, "balance_forecast")
    assert balance.attributes["basis"] == "previous_year"
    assert balance.attributes["advances_total_eur"] == 2160.0
    assert balance.state != STATE_UNKNOWN
    assert freezer_now is NOW


async def test_forecast_sensor_gives_balance_and_covering_advance(hass: HomeAssistant):
    await import_meter(hass, datetime(2026, 10, 8, tzinfo=BERLIN), datetime(2026, 12, 13, 11, tzinfo=BERLIN), 1.0)
    hass.states.async_set("sensor.test_forecast", "3000", {"unit_of_measurement": "kWh"})
    await setup_entry(hass, [subentry(CONTRACT_DATA | {"forecast_sensor": "sensor.test_forecast"})])
    balance = state_of(hass, "balance_forecast")
    assert balance.attributes["basis"] == "forecast_sensor"
    assert balance.attributes["remaining_kwh"] == 3000
    rest_days = 300
    expected_cost = (65 * 24 + 10) * 0.30 + 65 * 120 / 365 + 3000 * 0.30 + rest_days * 120 / 365
    assert balance.attributes["expected_cost_eur"] == pytest.approx(expected_cost, abs=0.02)
    assert float(balance.state) == pytest.approx(expected_cost - 2160, abs=0.02)
    covering = state_of(hass, "covering_advance")
    assert covering.attributes["basis"] == "forecast_sensor"
    assert covering.attributes["period_kwh"] == pytest.approx(65 * 24 + 10 + 3000, abs=0.01)
    assert float(covering.state) == pytest.approx(((65 * 24 + 10 + 3000) * 0.30 + 120) / 12, abs=0.01)


async def test_unusable_forecast_sensor_falls_back_and_is_reported(hass: HomeAssistant):
    await import_meter(hass, datetime(2026, 10, 8, tzinfo=BERLIN), datetime(2026, 12, 13, 11, tzinfo=BERLIN), 1.0)
    hass.states.async_set("sensor.test_forecast", "unavailable")
    await setup_entry(hass, [subentry(CONTRACT_DATA | {"forecast_sensor": "sensor.test_forecast"})])
    balance = state_of(hass, "balance_forecast")
    assert balance.state == STATE_UNKNOWN
    assert balance.attributes["missing"] == ["no_forecast_basis", "forecast_unavailable"]
    assert state_of(hass, "covering_advance").attributes["missing"] == ["no_forecast_basis", "forecast_unavailable"]


async def test_unknown_with_missing_codes(hass: HomeAssistant):
    data = CONTRACT_DATA | {"prices": [{**CONTRACT_DATA["prices"][0], "valid_from": "2027-01-01"}], "advances": []}
    await setup_entry(hass, [subentry(data)])
    price = state_of(hass, "energy_price")
    assert price.state == STATE_UNKNOWN
    assert price.attributes["missing"] == ["no_current_price"]
    assert price.attributes["energy_type"] == "electricity"
    assert state_of(hass, "fixed_costs").attributes["missing"] == ["no_current_price"]
    advance = state_of(hass, "advance")
    assert advance.state == STATE_UNKNOWN and advance.attributes["missing"] == ["no_advance"]
    cost = state_of(hass, "cost_billing_period")
    assert cost.state == STATE_UNKNOWN
    assert "no_statistics" in cost.attributes["missing"]
    assert state_of(hass, "advances_paid").attributes["missing"] == ["no_advance"]
    assert "no_advance" in state_of(hass, "balance_forecast").attributes["missing"]
    assert state_of(hass, "covering_advance").attributes["missing"] == ["no_forecast_basis", "no_current_price"]


async def test_period_not_started(hass: HomeAssistant):
    await setup_entry(hass, [subentry(CONTRACT_DATA | {"billing_start": "2027-01-01"})])
    cost = state_of(hass, "cost_billing_period")
    assert cost.state == STATE_UNKNOWN
    assert cost.attributes["missing"] == ["billing_start_in_future"]


async def test_unreadable_contract_data_makes_sensors_unavailable(hass: HomeAssistant):
    broken = {k: v for k, v in CONTRACT_DATA.items() if k != "prices"}
    await setup_entry(hass, [subentry(broken)])
    assert state_of(hass, "energy_price").state == "unavailable"


async def test_each_contract_is_a_device(hass: HomeAssistant):
    from homeassistant.helpers import device_registry as dr
    await setup_entry(hass, [subentry(), subentry(CONTRACT_DATA | {"name": "Wärmestrom"}, "c2", "Wärmestrom")])
    assert len(dr.async_get(hass).devices) == 2
    assert entity_id(hass, "c2_energy_price") is not None
    assert METER in CONTRACT_DATA["meter"]


async def test_unknown_fee_flagged_on_balance_and_covering_but_state_computed(hass: HomeAssistant):
    await import_meter(hass, datetime(2026, 10, 8, tzinfo=BERLIN), datetime(2026, 12, 13, 11, tzinfo=BERLIN), 1.0)
    hass.states.async_set("sensor.test_forecast", "3000", {"unit_of_measurement": "kWh"})
    fees = [{"valid_from": "2026-10-09", "label": "meter", "amount": 73.0, "period": "year", "billed_by": "unknown"}]
    await setup_entry(hass, [subentry(CONTRACT_DATA | {"fees": fees, "forecast_sensor": "sensor.test_forecast"})])
    balance = state_of(hass, "balance_forecast")
    assert balance.state != STATE_UNKNOWN
    assert balance.attributes["missing"] == ["fee_billing_unknown"]
    assert balance.attributes["unassigned_fees_eur"] == 73.0
    covering = state_of(hass, "covering_advance")
    assert covering.state != STATE_UNKNOWN
    assert covering.attributes["missing"] == ["fee_billing_unknown"]
    assert covering.attributes["unassigned_fees_eur"] == 73.0
    assert state_of(hass, "cost_billing_period").attributes["unknown_eur"] == round(65 * 73 / 365, 2)
    fixed = state_of(hass, "fixed_costs")
    assert fixed.state == "193.0"
    assert fixed.attributes["unknown_eur_year"] == 73
    assert fixed.attributes["by_supplier_eur_year"] == 120
    assert state_of(hass, "energy_price").attributes["price_schedule"][0]["fixed_eur_year"] == 193


async def test_gap_before_statistics_is_filled_from_meter_reading(hass: HomeAssistant):
    # Statistik beginnt am 01.11. bei Zählerstand 1000; Zählerstand zum Zeitraumbeginn laut Rechnung: 700
    await import_meter(hass, datetime(2026, 11, 1, tzinfo=BERLIN), datetime(2026, 12, 13, 11, tzinfo=BERLIN), 1.0,
                       state_offset=1000.0)
    data = CONTRACT_DATA | {"meter_readings": [{"date": "2026-10-09", "value": 700.0}]}
    await setup_entry(hass, [subentry(data)])
    cost = state_of(hass, "cost_billing_period")
    assert cost.state != STATE_UNKNOWN
    assert cost.attributes["gap_kwh"] == 300
    assert cost.attributes["gap_split"] == "single_price"
    rows_after_first = 42 * 24 + 10 - 1  # erste Zeile der Statistik hat keinen Verbrauch (change 0)
    assert cost.attributes["consumed_kwh"] == 300 + rows_after_first
    assert cost.attributes["energy_eur"] == round((300 + rows_after_first) * 0.30, 2)


async def test_statistics_gap_without_reading_stays_unknown(hass: HomeAssistant):
    await import_meter(hass, datetime(2026, 11, 1, tzinfo=BERLIN), datetime(2026, 12, 13, 11, tzinfo=BERLIN), 1.0)
    await setup_entry(hass)
    cost = state_of(hass, "cost_billing_period")
    assert cost.state == STATE_UNKNOWN
    assert cost.attributes["missing"] == ["statistics_start_after_period_start"]


async def test_inconsistent_meter_reading_is_reported(hass: HomeAssistant):
    await import_meter(hass, datetime(2026, 11, 1, tzinfo=BERLIN), datetime(2026, 12, 13, 11, tzinfo=BERLIN), 1.0,
                       state_offset=1000.0)
    data = CONTRACT_DATA | {"meter_readings": [{"date": "2026-10-09", "value": 5000.0}]}
    await setup_entry(hass, [subentry(data)])
    cost = state_of(hass, "cost_billing_period")
    assert cost.state == STATE_UNKNOWN
    assert cost.attributes["missing"] == ["meter_reading_inconsistent"]


@pytest.mark.parametrize(("value", "unit"), [("3000", "kWh"), ("3000000", "Wh"), ("3", "MWh")])
async def test_forecast_sensor_units_are_converted(hass: HomeAssistant, value, unit):
    await import_meter(hass, datetime(2026, 10, 8, tzinfo=BERLIN), datetime(2026, 12, 13, 11, tzinfo=BERLIN), 1.0)
    hass.states.async_set("sensor.test_forecast", value, {"unit_of_measurement": unit})
    await setup_entry(hass, [subentry(CONTRACT_DATA | {"forecast_sensor": "sensor.test_forecast"})])
    balance = state_of(hass, "balance_forecast")
    assert balance.attributes["basis"] == "forecast_sensor"
    assert balance.attributes["remaining_kwh"] == 3000
    assert "missing" not in balance.attributes


@pytest.mark.parametrize("attributes", [{"unit_of_measurement": "GWh"}, {}])
async def test_forecast_sensor_with_unsupported_unit_is_reported(hass: HomeAssistant, attributes):
    await import_meter(hass, datetime(2026, 10, 8, tzinfo=BERLIN), datetime(2026, 12, 13, 11, tzinfo=BERLIN), 1.0)
    hass.states.async_set("sensor.test_forecast", "3", attributes)
    await setup_entry(hass, [subentry(CONTRACT_DATA | {"forecast_sensor": "sensor.test_forecast"})])
    for key in ("balance_forecast", "covering_advance"):
        state = state_of(hass, key)
        assert state.state == STATE_UNKNOWN
        assert state.attributes["missing"] == ["no_forecast_basis", "forecast_unit_unsupported"]


async def test_forecast_sensor_recovering_triggers_new_calculation(hass: HomeAssistant):
    await import_meter(hass, datetime(2026, 10, 8, tzinfo=BERLIN), datetime(2026, 12, 13, 11, tzinfo=BERLIN), 1.0)
    hass.states.async_set("sensor.test_forecast", "unavailable")
    await setup_entry(hass, [subentry(CONTRACT_DATA | {"forecast_sensor": "sensor.test_forecast"})])
    assert "forecast_unavailable" in state_of(hass, "balance_forecast").attributes["missing"]
    hass.states.async_set("sensor.test_forecast", "3000", {"unit_of_measurement": "kWh"})
    await hass.async_block_till_done()
    balance = state_of(hass, "balance_forecast")
    assert balance.attributes["basis"] == "forecast_sensor"
    assert "missing" not in balance.attributes
