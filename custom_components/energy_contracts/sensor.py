"""Sensoren eines Vertrags: Preis, feste Kosten, Abschlag, Kosten im Zeitraum, Saldo, deckender Abschlag.

`energy_price` folgt dem Vertrag für andere Integrationen: Zustand = Arbeitspreis brutto in €/kWh, Attribute
`energy_type`, `price_schedule` (Liste `{valid_from, energy_price_eur_kwh, fixed_eur_year}`) und aktuelle feste Kosten.
Ist ein Wert nicht berechenbar, ist der Zustand unbekannt und das Attribut `missing` nennt die Gründe als Codes.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import EnergyContractsConfigEntry
from .const import DOMAIN
from .contract_core import active_fees, advance_at, fixed_eur_year_at, price_at, price_schedule
from .contract_core.keys import BILLED_BY_SEPARATE, BILLED_BY_SUPPLIER, BILLED_BY_UNKNOWN, CONF_ENERGY_TYPE, CONF_PRICE_GUARANTEE_UNTIL
from .coordinator import ContractCoordinator, ContractResult


# Währungssensoren tragen den ISO-Code, wie es `device_class: monetary` verlangt.
CURRENCY = "EUR"


def _iso(day: date | None) -> str | None:
    return None if day is None else day.isoformat()


def _round(value: float | None, digits: int = 2) -> float | None:
    return None if value is None else round(value, digits)


@dataclass(frozen=True, kw_only=True)
class ContractSensorDescription(SensorEntityDescription):
    """Beschreibung eines Vertrags-Sensors mit Wert, Attributen und Grund-Codes für „unbekannt“."""

    value_fn: Callable[[ContractResult], float | None]
    attrs_fn: Callable[[ContractResult], dict[str, Any]] = lambda result: {}
    missing_fn: Callable[[ContractResult], list[str]]


def _today(result: ContractResult) -> date:
    return result.today.date()


def _price_value(r: ContractResult) -> float | None:
    entry = price_at(r.contract.prices, _today(r))
    return _round(entry.energy_price_eur_kwh if entry else None, 5)


def _price_attrs(r: ContractResult) -> dict[str, Any]:
    today = _today(r)
    upcoming = next((e for e in r.contract.prices if e.valid_from > today), None)
    return {"energy_type": r.data[CONF_ENERGY_TYPE], "price_schedule": price_schedule(r.contract),
            "fixed_eur_year": _round(fixed_eur_year_at(r.contract, today)),
            "next_price": _round(upcoming.energy_price_eur_kwh, 5) if upcoming else None,
            "next_valid_from": _iso(upcoming.valid_from) if upcoming else None,
            "price_guarantee_until": r.data.get(CONF_PRICE_GUARANTEE_UNTIL)}


def _fixed_attrs(r: ContractResult) -> dict[str, Any]:
    today = _today(r)
    return {"by_supplier_eur_year": _round(fixed_eur_year_at(r.contract, today, BILLED_BY_SUPPLIER)),
            "separate_eur_year": _round(fixed_eur_year_at(r.contract, today, BILLED_BY_SEPARATE)),
            "unknown_eur_year": _round(fixed_eur_year_at(r.contract, today, BILLED_BY_UNKNOWN)),
            "fees": [{"label": f.label, "amount_eur_year": _round(f.amount_eur_year), "billed_by": f.billed_by}
                     for f in active_fees(r.contract.fees, today)]}


def _advance_attrs(r: ContractResult) -> dict[str, Any]:
    today = _today(r)
    upcoming = next((a for a in r.contract.advances if a.valid_from > today), None)
    ev = r.evaluation
    return {"advance_schedule": [{"valid_from": _iso(a.valid_from), "amount": _round(a.amount)}
                                 for a in r.contract.advances],
            "next_advance": _round(upcoming.amount) if upcoming else None,
            "next_valid_from": _iso(upcoming.valid_from) if upcoming else None,
            "advances_per_period": r.contract.advances_per_period,
            "billing_start": _iso(ev.period_start), "billing_end": _iso(ev.period_end),
            "due_dates": [{"date": _iso(d), "amount": _round(a)} for d, a in ev.due_dates]}


def _advance_value(r: ContractResult) -> float | None:
    entry = advance_at(r.contract.advances, _today(r))
    return _round(entry.amount if entry else None)


def _missing(key: str) -> Callable[[ContractResult], list[str]]:
    return lambda r: list(r.evaluation.missing.get(key, []))


DESCRIPTIONS: tuple[ContractSensorDescription, ...] = (
    ContractSensorDescription(
        key="energy_price", translation_key="energy_price", native_unit_of_measurement="€/kWh",
        suggested_display_precision=4, value_fn=_price_value, attrs_fn=_price_attrs,
        missing_fn=lambda r: [] if _price_value(r) is not None else ["no_current_price"]),
    ContractSensorDescription(
        key="fixed_costs", translation_key="fixed_costs", native_unit_of_measurement="€/a",
        suggested_display_precision=2,
        value_fn=lambda r: _round(fixed_eur_year_at(r.contract, _today(r))), attrs_fn=_fixed_attrs,
        missing_fn=lambda r: [] if fixed_eur_year_at(r.contract, _today(r)) is not None else ["no_current_price"]),
    ContractSensorDescription(
        key="advance", translation_key="advance", device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY, suggested_display_precision=2,
        value_fn=_advance_value, attrs_fn=_advance_attrs,
        missing_fn=lambda r: [] if _advance_value(r) is not None else ["no_advance"]),
    ContractSensorDescription(
        key="cost_billing_period", translation_key="cost_billing_period", device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY, suggested_display_precision=2,
        value_fn=lambda r: _round(r.evaluation.cost_eur),
        attrs_fn=lambda r: {"energy_eur": _round(r.evaluation.energy_eur), "fixed_eur": _round(r.evaluation.fixed_eur),
                            "one_offs_eur": _round(r.evaluation.one_offs_eur),
                            "separate_eur": _round(r.evaluation.separate_eur),
                            "unknown_eur": _round(r.evaluation.unknown_eur),
                            "consumed_kwh": _round(r.evaluation.consumed_kwh),
                            "gap_kwh": _round(r.evaluation.gap_kwh), "gap_split": r.evaluation.gap_split},
        missing_fn=_missing("cost")),
    ContractSensorDescription(
        key="advances_paid", translation_key="advances_paid", device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY, suggested_display_precision=2,
        value_fn=lambda r: _round(r.evaluation.advances_paid_eur),
        attrs_fn=lambda r: {"count": r.evaluation.advances_paid_count}, missing_fn=_missing("advances")),
    ContractSensorDescription(
        key="balance_forecast", translation_key="balance_forecast", device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY, suggested_display_precision=2,
        value_fn=lambda r: _round(r.evaluation.balance_eur),
        attrs_fn=lambda r: {"basis": r.evaluation.remaining_basis,
                            "expected_cost_eur": _round(r.evaluation.expected_cost_eur),
                            "advances_total_eur": _round(r.evaluation.advances_total_eur),
                            "remaining_kwh": _round(r.evaluation.remaining_kwh),
                            "unassigned_fees_eur": _round(r.evaluation.unassigned_fees_eur)},
        missing_fn=_missing("balance")),
    ContractSensorDescription(
        key="covering_advance", translation_key="covering_advance", device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY, suggested_display_precision=2,
        value_fn=lambda r: _round(r.evaluation.covering_advance_eur),
        attrs_fn=lambda r: {"period_kwh": _round(r.evaluation.covering_kwh), "basis": r.evaluation.covering_basis,
                            "unassigned_fees_eur": _round(r.evaluation.unassigned_fees_eur)},
        missing_fn=_missing("covering")),
)


async def async_setup_entry(hass: HomeAssistant, entry: EnergyContractsConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    for subentry_id, coordinator in entry.runtime_data.items():
        async_add_entities([ContractSensor(coordinator, description) for description in DESCRIPTIONS],
                           config_subentry_id=subentry_id)


class ContractSensor(CoordinatorEntity[ContractCoordinator], SensorEntity):
    """Ein Wert eines Vertrags; das Gerät ist der Vertrag (Untereintrag)."""

    _attr_has_entity_name = True
    entity_description: ContractSensorDescription

    def __init__(self, coordinator: ContractCoordinator, description: ContractSensorDescription) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        subentry = coordinator.subentry
        self._attr_unique_id = f"{subentry.subentry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, subentry.subentry_id)}, name=subentry.title,
                                            manufacturer="NuckNuck", model="Energievertrag",
                                            entry_type=DeviceEntryType.SERVICE)

    @property
    def native_value(self) -> float | None:
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        result = self.coordinator.data
        attrs = self.entity_description.attrs_fn(result)
        if missing := self.entity_description.missing_fn(result):
            attrs["missing"] = missing
        return attrs
