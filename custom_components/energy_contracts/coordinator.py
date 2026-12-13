"""Stündliche Berechnung eines Vertrags aus Vertragsdaten, Zähler-Statistik und optionalem Prognose-Sensor."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta
import logging
import math
from typing import Any

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT
from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import UPDATE_INTERVAL_HOURS
from .contract_core import Contract, Evaluation, add_months, billing_period, evaluate
from .contract_core.evaluation import MISSING_FORECAST_UNAVAILABLE, MISSING_FORECAST_UNIT
from .contract_core.keys import CONF_FORECAST_SENSOR, CONF_METER

_LOGGER = logging.getLogger(__name__)

# Einheiten des Prognose-Sensors → Faktor auf kWh
FORECAST_UNIT_FACTORS = {"kWh": 1.0, "Wh": 0.001, "MWh": 1000.0}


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

    @callback
    def async_track_forecast(self) -> CALLBACK_TYPE | None:
        """Rechnet sofort neu, sobald der Prognose-Sensor wieder einen brauchbaren Wert hat.

        Der Prognose-Sensor hängt oft selbst von den Sensoren dieser Integration ab und ist nach einem Neuladen kurz
        nicht verfügbar; ohne Nachrechnen bliebe der Saldo bis zum nächsten stündlichen Lauf unbekannt. Solange der
        letzte Lauf den Sensor nutzen konnte, löst eine Änderung keinen Lauf aus (die Zähler-Statistik wird nicht bei
        jeder Änderung der Prognose neu gelesen).
        """
        entity_id = self.subentry.data.get(CONF_FORECAST_SENSOR)
        if not entity_id:
            return None

        @callback
        def _changed(event: Event[EventStateChangedData]) -> None:
            issue = self._forecast(self.subentry.data)[1]
            last = self.data.evaluation.missing if self.data else {}
            if issue is None and any(MISSING_FORECAST_UNAVAILABLE in codes for codes in last.values()):
                self.hass.async_create_task(self.async_request_refresh())

        return async_track_state_change_event(self.hass, [entity_id], _changed)

    async def _async_update_data(self) -> ContractResult:
        data = dict(self.subentry.data)
        try:
            contract = Contract.from_data(data)
        except (KeyError, ValueError, TypeError) as err:
            raise UpdateFailed(f"Vertragsdaten unlesbar: {err!r}") from err
        now = dt_util.now().replace(tzinfo=None)
        hours, first_hour_meter = await self._async_hours(contract, now)
        forecast_kwh, forecast_issue = self._forecast(data)
        result = evaluate(contract, now, hours, forecast_kwh, first_hour_meter, forecast_issue)
        return ContractResult(contract, result, now, data)

    async def _async_hours(self, contract: Contract,
                           now: datetime) -> tuple[list[tuple[datetime, float]], float | None]:
        """Stundenwerte des Zählers (kWh) ab einem Tag vor dem frühesten benötigten Zeitpunkt bis jetzt.

        Dazu der Zählerstand zu Beginn der ersten Statistikstunde: `state` ist der Zählerstand am Ende der Stunde,
        `change` der Verbrauch der Stunde, also ist `state − change` der Stand zu Stundenbeginn. Fehlt `change` (erste
        Zeile der Statistik), zählt die Stunde als 0 kWh; die Summe aus Lücke und Stundenwerten bleibt dieselbe.
        """
        period = billing_period(contract.billing_start, contract.billing_months, now.date())
        if period is None:
            return [], None
        start = add_months(period[0], -max(12, contract.billing_months)) - timedelta(days=1)
        zone = dt_util.get_default_time_zone()
        start_utc = datetime.combine(start, time(), tzinfo=zone)
        meter = self.subentry.data[CONF_METER]
        rows = (await get_instance(self.hass).async_add_executor_job(
            statistics_during_period, self.hass, start_utc, None, {meter}, "hour", {"energy": "kWh"},
            {"change", "state"})).get(meter, [])
        hours = []
        for row in rows:
            if (change := row.get("change")) is not None:
                local = dt_util.as_local(dt_util.utc_from_timestamp(row["start"])).replace(tzinfo=None)
                hours.append((local, float(change)))
        first_hour_meter = None
        if rows and rows[0].get("state") is not None:
            first_hour_meter = float(rows[0]["state"]) - float(rows[0].get("change") or 0.0)
        return sorted(hours), first_hour_meter

    def _forecast(self, data: dict[str, Any]) -> tuple[float | None, str | None]:
        """Erwarteter Restverbrauch in kWh und ein Code, wenn der eingetragene Sensor nicht nutzbar ist.

        Ohne eingetragenen Sensor gibt es keinen Code. Ist er eingetragen, aber sein Zustand fehlt, ist nicht numerisch
        oder negativ, meldet `forecast_unavailable`, eine fremde oder fehlende Einheit `forecast_unit_unsupported`;
        die Rechnung weicht dann auf das Vorjahr aus, aber nicht still.
        """
        entity_id = data.get(CONF_FORECAST_SENSOR)
        if not entity_id:
            return None, None
        if (state := self.hass.states.get(entity_id)) is None:
            return None, MISSING_FORECAST_UNAVAILABLE
        try:
            value = float(state.state)
        except ValueError:
            return None, MISSING_FORECAST_UNAVAILABLE
        if not math.isfinite(value) or value < 0:
            return None, MISSING_FORECAST_UNAVAILABLE
        factor = FORECAST_UNIT_FACTORS.get(state.attributes.get(ATTR_UNIT_OF_MEASUREMENT))
        if factor is None:
            return None, MISSING_FORECAST_UNIT
        return value * factor, None
