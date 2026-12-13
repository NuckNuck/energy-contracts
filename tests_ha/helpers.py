"""Hilfen für HA-Tests: Vertrag als Untereintrag, Zähler-Statistik importieren, Eintrag einrichten."""

from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.components.recorder.statistics import StatisticData, StatisticMetaData, async_import_statistics
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.recorder.common import async_wait_recording_done

from custom_components.energy_contracts.const import DOMAIN

BERLIN = ZoneInfo("Europe/Berlin")
NOW = datetime(2026, 12, 13, 10, 30, tzinfo=BERLIN)
METER = "sensor.test_meter"

CONTRACT_DATA: dict[str, Any] = {
    "name": "Teststrom", "energy_type": "electricity", "meter": METER, "billing_start": "2026-10-09",
    "billing_months": 12, "advances_per_period": 12, "advance_day": 1,
    "prices": [{"valid_from": "2026-10-09", "energy_price": 30.0, "energy_price_unit": "ct_per_kwh",
                "base_fee": 10.0, "base_fee_period": "month"}],
    "fees": [{"valid_from": "2026-10-09", "label": "meter", "amount": 36.5, "period": "year",
              "billed_by": "separate"}],
    "advances": [{"valid_from": "2026-11-01", "amount": 180.0}], "one_offs": [],
}


def subentry(data: dict[str, Any] | None = None, subentry_id: str = "c1", title: str = "Teststrom") -> dict[str, Any]:
    return {"subentry_type": "contract", "title": title, "subentry_id": subentry_id, "unique_id": None,
            "data": data if data is not None else CONTRACT_DATA}


async def import_meter(hass: HomeAssistant, start: datetime, end: datetime, kwh_per_hour: float = 1.0,
                       state_offset: float = 0.0) -> None:
    """Stundenstatistik `[start, end)` des Zählers mit konstantem Verbrauch (aufsummiert).

    `state_offset` ist der Zählerstand, bei dem die Statistik beginnt (`state` = Offset + Summe).
    """
    stats, moment, total = [], start, 0.0
    while moment < end:
        stats.append(StatisticData(start=moment, state=state_offset + total, sum=total))
        total += kwh_per_hour
        moment += timedelta(hours=1)
    metadata = StatisticMetaData(has_sum=True, mean_type=StatisticMeanType.NONE, name=None, source="recorder",
                                 statistic_id=METER, unit_class="energy", unit_of_measurement="kWh")
    async_import_statistics(hass, metadata, stats)
    await async_wait_recording_done(hass)


async def setup_entry(hass: HomeAssistant, subentries: list[dict[str, Any]] | None = None) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, title="Energieverträge", data={}, unique_id=DOMAIN,
                            subentries_data=subentries if subentries is not None else [subentry()])
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def entity_id(hass: HomeAssistant, unique_id: str) -> str | None:
    return er.async_get(hass).async_get_entity_id("sensor", DOMAIN, unique_id)
