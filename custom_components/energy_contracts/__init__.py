"""Energieverträge: Preise, Abschläge und Abrechnungszeitraum eigener Verträge, daraus Kosten und erwarteter Saldo."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import SUBENTRY_CONTRACT
from .coordinator import ContractCoordinator

PLATFORMS = [Platform.SENSOR]

type EnergyContractsConfigEntry = ConfigEntry[dict[str, ContractCoordinator]]


async def async_setup_entry(hass: HomeAssistant, entry: EnergyContractsConfigEntry) -> bool:
    # Zuerst anmelden: Wird ein Vertrag geändert, solange die Einrichtung noch läuft (erster Lauf nach dem Start kann
    # dauern), lädt die Integration danach neu, statt mit den alten Vertragsdaten weiterzurechnen.
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    coordinators = {sub.subentry_id: ContractCoordinator(hass, entry, sub)
                    for sub in entry.subentries.values() if sub.subentry_type == SUBENTRY_CONTRACT}
    # Ein Fehler beim ersten Lauf hält die Einrichtung nicht auf: Die Sensoren sind dann nicht verfügbar.
    for coordinator in coordinators.values():
        await coordinator.async_refresh()
        if (unsub := coordinator.async_track_forecast()) is not None:
            entry.async_on_unload(unsub)
    entry.runtime_data = coordinators
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_reload(hass: HomeAssistant, entry: EnergyContractsConfigEntry) -> None:
    """Untereintrag geändert, hinzugefügt oder entfernt → neu einrichten."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: EnergyContractsConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
