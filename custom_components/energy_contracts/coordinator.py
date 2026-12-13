"""Stündliche Berechnung eines Vertrags aus Vertragsdaten, Zähler-Statistik und optionalem Prognose-Sensor."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta
import logging
import math
from typing import Any

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import UPDATE_INTERVAL_HOURS
from .contract_core import Contract, Evaluation, add_months, billing_period, evaluate
from .contract_core.keys import CONF_FORECAST_SENSOR, CONF_METER

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class ContractResult:
    """Ergebnis eines Laufs: Vertrag, Rechnung und Stichtag, auf den sich die Sensoren beziehen."""

    contract: Contract
    evaluation: Evaluation
    today: datetime
    data: dict[str, Any]


class ContractCoordinator(DataUpdateCoordinator[ContractResult]):
    """Rechnet einen Vertrag (Untereintrag) stündlich neu."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, subentry: ConfigSubentry) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=f"{entry.title} {subentry.title}",
                         update_interval=timedelta(hours=UPDATE_INTERVAL_HOURS))
        self.subentry = subentry

    async def _async_update_data(self) -> ContractResult:
        data = dict(self.subentry.data)
        try:
            contract = Contract.from_data(data)
        except (KeyError, ValueError, TypeError) as err:
            raise UpdateFailed(f"Vertragsdaten unlesbar: {err!r}") from err
        now = dt_util.now().replace(tzinfo=None)
        hours = await self._async_hours(contract, now)
        result = evaluate(contract, now, hours, self._forecast_kwh(data))
        return ContractResult(contract, result, now, data)

    async def _async_hours(self, contract: Contract, now: datetime) -> list[tuple[datetime, float]]:
        """Stundenwerte des Zählers (kWh) ab einem Tag vor dem frühesten benötigten Zeitpunkt bis jetzt."""
        period = billing_period(contract.billing_start, contract.billing_months, now.date())
        if period is None:
            return []
        start = add_months(period[0], -max(12, contract.billing_months)) - timedelta(days=1)
        zone = dt_util.get_default_time_zone()
        start_utc = datetime.combine(start, time(), tzinfo=zone)
        meter = self.subentry.data[CONF_METER]
        rows = await get_instance(self.hass).async_add_executor_job(
            statistics_during_period, self.hass, start_utc, None, {meter}, "hour", {"energy": "kWh"}, {"change"})
        hours = []
        for row in rows.get(meter, []):
            change = row.get("change")
            if change is None:
                continue
            local = dt_util.as_local(dt_util.utc_from_timestamp(row["start"])).replace(tzinfo=None)
            hours.append((local, float(change)))
        return sorted(hours)

    def _forecast_kwh(self, data: dict[str, Any]) -> float | None:
        entity_id = data.get(CONF_FORECAST_SENSOR)
        if not entity_id or (state := self.hass.states.get(entity_id)) is None:
            return None
        try:
            value = float(state.state)
        except ValueError:
            return None
        return value if math.isfinite(value) and value >= 0 else None
