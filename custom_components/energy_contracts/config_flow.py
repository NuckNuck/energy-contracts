"""Einrichtung und Pflege der Verträge.

Die Integration selbst hat keine Einstellungen. Jeder Vertrag ist ein Untereintrag (`contract`): „Vertrag hinzufügen“
fragt Stammdaten und den ersten Preis ab. „Neu konfigurieren“ öffnet ein Menü, mit dem Stammdaten geändert und
Preise, Gebühren, Abschläge, Einmalbeträge und Zählerstände ergänzt oder entfernt werden. Änderungen gelten erst mit
„Speichern und schließen“.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, ConfigSubentryFlow, SubentryFlowResult
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import DOMAIN, SUBENTRY_CONTRACT, TITLE
from .contract_core.keys import (BILLED_BY, BILLED_BY_SUPPLIER, CONF_ADVANCE_DAY, CONF_ADVANCES,
                                 CONF_ADVANCES_PER_PERIOD, CONF_AMOUNT, CONF_BASE_FEE, CONF_BASE_FEE_PERIOD,
                                 CONF_BILLED_BY, CONF_BILLING_MONTHS, CONF_BILLING_START, CONF_DATE,
                                 CONF_ENERGY_PRICE, CONF_ENERGY_PRICE_UNIT, CONF_ENERGY_TYPE, CONF_FEES,
                                 CONF_FORECAST_SENSOR, CONF_LABEL, CONF_METER, CONF_METER_READINGS, CONF_NAME, CONF_ONE_OFFS, CONF_PERIOD,
                                 CONF_PRICE_GUARANTEE_UNTIL, CONF_PRICES, CONF_SUPPLIER, CONF_VALID_FROM,
                                 CONF_VALUE, ENERGY_ELECTRICITY, PERIOD_MONTH, PERIOD_YEAR, UNIT_CT_PER_KWH, UNIT_EUR_PER_KWH)

SELECTABLE_ENERGY_TYPES = [ENERGY_ELECTRICITY]
LIST_KEYS = (CONF_PRICES, CONF_FEES, CONF_ADVANCES, CONF_ONE_OFFS, CONF_METER_READINGS)
MASTER_KEYS = (CONF_NAME, CONF_ENERGY_TYPE, CONF_METER, CONF_SUPPLIER, CONF_BILLING_START, CONF_BILLING_MONTHS,
               CONF_ADVANCES_PER_PERIOD, CONF_ADVANCE_DAY, CONF_PRICE_GUARANTEE_UNTIL, CONF_FORECAST_SENSOR)

# Titel der Listeneinträge im Auswahlmenü „Eintrag entfernen“; Übersetzungen für Beschriftungen gibt es dort nicht.
KIND_LABELS = {
    "de": {CONF_PRICES: "Preis", CONF_FEES: "Gebühr", CONF_ADVANCES: "Abschlag", CONF_ONE_OFFS: "Einmalbetrag",
           CONF_METER_READINGS: "Zählerstand"},
    "en": {CONF_PRICES: "Price", CONF_FEES: "Fee", CONF_ADVANCES: "Advance", CONF_ONE_OFFS: "One-off",
           CONF_METER_READINGS: "Meter reading"},
}
FROM_WORD = {"de": "ab", "en": "from"}


def _number(minimum: float | None = 0) -> selector.NumberSelector:
    """Zahleneingabe ohne Schritt-Vorgabe; ohne `minimum` sind negative Beträge erlaubt."""
    config = selector.NumberSelectorConfig(step="any", mode=selector.NumberSelectorMode.BOX)
    if minimum is not None:
        config["min"] = minimum
    return selector.NumberSelector(config)


def _int_number(minimum: int, maximum: int) -> selector.NumberSelector:
    return selector.NumberSelector(selector.NumberSelectorConfig(
        min=minimum, max=maximum, step=1, mode=selector.NumberSelectorMode.BOX))


def _select(options: list[str], translation_key: str) -> selector.SelectSelector:
    return selector.SelectSelector(selector.SelectSelectorConfig(
        options=options, mode=selector.SelectSelectorMode.DROPDOWN, translation_key=translation_key))


def _suggest(value: Any) -> dict[str, Any]:
    return {"suggested_value": value}


def master_schema(data: dict[str, Any], *, new: bool) -> vol.Schema:
    """Stammdaten; die Energieart wird nur beim Anlegen gewählt."""
    schema: dict[Any, Any] = {vol.Required(CONF_NAME, description=_suggest(data.get(CONF_NAME))): selector.TextSelector()}
    if new:
        schema[vol.Required(CONF_ENERGY_TYPE, default=ENERGY_ELECTRICITY)] = _select(SELECTABLE_ENERGY_TYPES,
                                                                                   "energy_type")
    schema |= {
        vol.Required(CONF_METER, description=_suggest(data.get(CONF_METER))): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="sensor", device_class="energy")),
        vol.Optional(CONF_SUPPLIER, description=_suggest(data.get(CONF_SUPPLIER))): selector.TextSelector(),
        vol.Required(CONF_BILLING_START, description=_suggest(data.get(CONF_BILLING_START))): selector.DateSelector(),
        vol.Required(CONF_BILLING_MONTHS, default=data.get(CONF_BILLING_MONTHS, 12)): _int_number(1, 12),
        vol.Required(CONF_ADVANCES_PER_PERIOD, default=data.get(CONF_ADVANCES_PER_PERIOD, 12)): _int_number(1, 12),
        vol.Required(CONF_ADVANCE_DAY, default=data.get(CONF_ADVANCE_DAY, 1)): _int_number(1, 28),
        vol.Optional(CONF_PRICE_GUARANTEE_UNTIL,
                     description=_suggest(data.get(CONF_PRICE_GUARANTEE_UNTIL))): selector.DateSelector(),
        vol.Optional(CONF_FORECAST_SENSOR, description=_suggest(data.get(CONF_FORECAST_SENSOR))):
            selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor")),
    }
    return vol.Schema(schema)


def price_schema(suggested_date: str | None = None) -> vol.Schema:
    return vol.Schema({
        vol.Required(CONF_VALID_FROM, description=_suggest(suggested_date)): selector.DateSelector(),
        vol.Required(CONF_ENERGY_PRICE): _number(),
        vol.Required(CONF_ENERGY_PRICE_UNIT, default=UNIT_CT_PER_KWH): _select(
            [UNIT_CT_PER_KWH, UNIT_EUR_PER_KWH], "price_unit"),
        vol.Required(CONF_BASE_FEE, default=0): _number(),
        vol.Required(CONF_BASE_FEE_PERIOD, default=PERIOD_MONTH): _select([PERIOD_MONTH, PERIOD_YEAR], "period"),
    })


FEE_SCHEMA = vol.Schema({
    vol.Required(CONF_VALID_FROM): selector.DateSelector(),
    vol.Required(CONF_LABEL): selector.TextSelector(),
    vol.Required(CONF_AMOUNT): _number(None),
    vol.Required(CONF_PERIOD, default=PERIOD_MONTH): _select([PERIOD_MONTH, PERIOD_YEAR], "period"),
    vol.Required(CONF_BILLED_BY, default=BILLED_BY_SUPPLIER): _select(list(BILLED_BY), "billed_by"),
})
ADVANCE_SCHEMA = vol.Schema({
    vol.Required(CONF_VALID_FROM): selector.DateSelector(),
    vol.Required(CONF_AMOUNT): _number(),
})
METER_READING_SCHEMA = vol.Schema({
    vol.Required(CONF_DATE): selector.DateSelector(),
    vol.Required(CONF_VALUE): _number(),
})
ONE_OFF_SCHEMA = vol.Schema({
    vol.Required(CONF_DATE): selector.DateSelector(),
    vol.Required(CONF_LABEL): selector.TextSelector(),
    vol.Required(CONF_AMOUNT): _number(None),
})


def _master_from_input(user_input: dict[str, Any]) -> dict[str, Any]:
    data = dict(user_input)
    for key in (CONF_BILLING_MONTHS, CONF_ADVANCES_PER_PERIOD, CONF_ADVANCE_DAY):
        data[key] = int(data[key])
    return data


def _entry_from_input(user_input: dict[str, Any]) -> dict[str, Any]:
    entry = dict(user_input)
    for key in (CONF_ENERGY_PRICE, CONF_BASE_FEE, CONF_AMOUNT, CONF_VALUE):
        if key in entry:
            entry[key] = float(entry[key])
    return entry


PERIOD_WORDS = {"de": {PERIOD_MONTH: "Monat", PERIOD_YEAR: "Jahr"}, "en": {PERIOD_MONTH: "month", PERIOD_YEAR: "year"}}
PRICE_UNIT_WORDS = {UNIT_CT_PER_KWH: "ct/kWh", UNIT_EUR_PER_KWH: "€/kWh"}


def entry_label(kind: str, entry: dict[str, Any], language: str) -> str:
    """Lesbare Beschriftung eines Listeneintrags, z. B. „Preis ab 2026-11-01: 30 ct/kWh, 10 €/Monat“."""
    lang = "de" if language.startswith("de") else "en"
    head = KIND_LABELS[lang][kind]
    since = f"{FROM_WORD[lang]} {entry.get(CONF_VALID_FROM)}"
    if kind == CONF_PRICES:
        return (f"{head} {since}: {entry[CONF_ENERGY_PRICE]:g} {PRICE_UNIT_WORDS[entry[CONF_ENERGY_PRICE_UNIT]]}, "
                f"{entry[CONF_BASE_FEE]:g} €/{PERIOD_WORDS[lang][entry[CONF_BASE_FEE_PERIOD]]}")
    if kind == CONF_FEES:
        return (f"{head} {entry[CONF_LABEL]} {since}: {entry[CONF_AMOUNT]:g} "
                f"€/{PERIOD_WORDS[lang][entry[CONF_PERIOD]]}")
    if kind == CONF_ADVANCES:
        return f"{head} {since}: {entry[CONF_AMOUNT]:g} €"
    if kind == CONF_METER_READINGS:
        return f"{head} {entry[CONF_DATE]}: {entry[CONF_VALUE]:g} kWh"
    return f"{head} {entry[CONF_LABEL]} {entry[CONF_DATE]}: {entry[CONF_AMOUNT]:g} €"


class EnergyContractsConfigFlow(ConfigFlow, domain=DOMAIN):
    """Einmalige Einrichtung ohne Einstellungen; die Verträge kommen als Untereinträge."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        if user_input is not None:
            return self.async_create_entry(title=TITLE, data={})
        return self.async_show_form(step_id="user")

    @classmethod
    @callback
    def async_get_supported_subentry_types(cls, config_entry: Any) -> dict[str, type[ConfigSubentryFlow]]:
        return {SUBENTRY_CONTRACT: ContractSubentryFlow}


class ContractSubentryFlow(ConfigSubentryFlow):
    """Vertrag anlegen (Stammdaten, erster Preis) und pflegen (Menü)."""

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}

    # --- Anlegen ----------------------------------------------------------------------------------------------

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        if user_input is not None:
            self._data = _master_from_input(user_input)
            return await self.async_step_first_price()
        return self.async_show_form(step_id="user", data_schema=master_schema({}, new=True))

    async def async_step_first_price(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        if user_input is not None:
            data = self._data | {CONF_PRICES: [_entry_from_input(user_input)], CONF_FEES: [], CONF_ADVANCES: [],
                                 CONF_ONE_OFFS: [],
                                 CONF_METER_READINGS: []}
            return self.async_create_entry(title=data[CONF_NAME], data=data)
        return self.async_show_form(step_id="first_price",
                                    data_schema=price_schema(self._data.get(CONF_BILLING_START)))

    # --- Pflegen ----------------------------------------------------------------------------------------------

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        if not self._data:
            # Listen, die ältere Verträge noch nicht haben (z. B. Zählerstände), beginnen leer.
            self._data = {key: [] for key in LIST_KEYS} | deepcopy(dict(self._get_reconfigure_subentry().data))
        return self.async_show_menu(step_id="reconfigure", menu_options=[
            "master", "add_price", "add_fee", "add_advance", "add_one_off", "add_meter_reading", "remove", "done"])

    async def async_step_done(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return self.async_update_and_abort(self._get_entry(), self._get_reconfigure_subentry(),
                                           title=self._data[CONF_NAME], data=self._data)

    async def async_step_master(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        if user_input is not None:
            kept = {k: v for k, v in self._data.items() if k in LIST_KEYS or k == CONF_ENERGY_TYPE}
            self._data = kept | _master_from_input(user_input)
            return await self.async_step_reconfigure()
        return self.async_show_form(step_id="master", data_schema=master_schema(self._data, new=False))

    async def async_step_add_price(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self._add_entry("add_price", CONF_PRICES, price_schema(), user_input, (CONF_VALID_FROM,))

    async def async_step_add_fee(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self._add_entry("add_fee", CONF_FEES, FEE_SCHEMA, user_input, (CONF_LABEL, CONF_VALID_FROM))

    async def async_step_add_advance(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self._add_entry("add_advance", CONF_ADVANCES, ADVANCE_SCHEMA, user_input, (CONF_VALID_FROM,))

    async def async_step_add_one_off(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self._add_entry("add_one_off", CONF_ONE_OFFS, ONE_OFF_SCHEMA, user_input, None)

    async def async_step_add_meter_reading(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self._add_entry("add_meter_reading", CONF_METER_READINGS, METER_READING_SCHEMA, user_input,
                                     (CONF_DATE,), CONF_DATE)

    async def _add_entry(self, step_id: str, list_key: str, schema: vol.Schema, user_input: dict[str, Any] | None,
                         unique_on: tuple[str, ...] | None, error_field: str = CONF_VALID_FROM) -> SubentryFlowResult:
        """Eintrag anhängen. Gleicher Schlüssel (`unique_on`) wie ein vorhandener Eintrag wird nie überschrieben."""
        errors: dict[str, str] = {}
        if user_input is not None:
            entry = _entry_from_input(user_input)
            if unique_on and any(all(old[k] == entry[k] for k in unique_on) for old in self._data[list_key]):
                errors[error_field] = "duplicate_valid_from"
            else:
                self._data[list_key] = [*self._data[list_key], entry]
                return await self.async_step_reconfigure()
        return self.async_show_form(step_id=step_id, errors=errors,
                                    data_schema=self.add_suggested_values_to_schema(schema, user_input))

    async def async_step_remove(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        if user_input is not None:
            list_key, index = user_input["entry"].split(":")
            self._data[list_key] = [e for i, e in enumerate(self._data[list_key]) if i != int(index)]
            return await self.async_step_reconfigure()
        language = self.hass.config.language
        options = [selector.SelectOptionDict(value=f"{key}:{i}", label=entry_label(key, entry, language))
                   for key in LIST_KEYS for i, entry in enumerate(self._data[key])]
        if not options:
            return await self.async_step_reconfigure()
        return self.async_show_form(step_id="remove", data_schema=vol.Schema({
            vol.Required("entry"): selector.SelectSelector(selector.SelectSelectorConfig(
                options=options, mode=selector.SelectSelectorMode.LIST))}))
