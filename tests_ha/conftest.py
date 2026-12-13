"""Gemeinsame Fixtures der HA-Tests. Aufruf (venv mit pytest-homeassistant-custom-component): pytest

Die Uhr steht auf dem 13.12.2026, 10:30 Uhr (Europe/Berlin). Der Zähler-Verlauf kommt als importierte
Langzeitstatistik; Tests greifen nie aufs Netz zu.
"""

import pytest

from .helpers import NOW


@pytest.fixture(autouse=True)
async def auto_enable_custom_integrations(recorder_mock, enable_custom_integrations, hass, freezer):
    """Recorder vor `hass` starten, Custom Integrations erlauben, Zeitzone und Uhr festlegen."""
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(NOW)
    yield
