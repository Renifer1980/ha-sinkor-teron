"""Invital Sinkor Teron lamp integration."""

from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DEFAULT_PORT, DOMAIN, SCAN_INTERVAL_SECONDS
from .protocol import SinkorState, SinkorTeronClient, SinkorTeronError

_LOGGER = logging.getLogger(__name__)
PLATFORMS: list[Platform] = [Platform.LIGHT]

type SinkorTeronConfigEntry = ConfigEntry[SinkorTeronData]


class SinkorTeronData:
    """Runtime data."""

    def __init__(self, client: SinkorTeronClient, coordinator: DataUpdateCoordinator[SinkorState]) -> None:
        self.client = client
        self.coordinator = coordinator


async def async_setup_entry(hass: HomeAssistant, entry: SinkorTeronConfigEntry) -> bool:
    """Set up from a config entry."""
    client = SinkorTeronClient(entry.data[CONF_HOST], entry.data.get(CONF_PORT, DEFAULT_PORT))

    async def _async_update() -> SinkorState:
        try:
            return await client.async_get_state()
        except SinkorTeronError as err:
            raise UpdateFailed(str(err)) from err

    coordinator: DataUpdateCoordinator[SinkorState] = DataUpdateCoordinator(
        hass,
        _LOGGER,
        config_entry=entry,
        name=DOMAIN,
        update_method=_async_update,
        update_interval=timedelta(seconds=SCAN_INTERVAL_SECONDS),
    )
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = SinkorTeronData(client, coordinator)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_update_listener(hass: HomeAssistant, entry: SinkorTeronConfigEntry) -> None:
    """Reload the entry when host/port changes (options flow)."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: SinkorTeronConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
