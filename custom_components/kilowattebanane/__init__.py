"""The Kilowatt e Banane integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import CONF_CLIENTE, CONF_POTENZA_KW, CONF_ZONE, DEFAULT_CLIENTE, DEFAULT_POTENZA_KW, DEFAULT_ZONE
from .coordinator import KwbCoordinator

PLATFORMS: list[Platform] = [Platform.SENSOR]


def merged_config(entry: ConfigEntry) -> dict:
    """Entry data overridden by options."""
    return {**entry.data, **entry.options}


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Kilowatt e Banane from a config entry."""
    cfg = merged_config(entry)
    coordinator = KwbCoordinator(
        hass,
        cfg.get(CONF_ZONE, DEFAULT_ZONE),
        cfg.get(CONF_CLIENTE, DEFAULT_CLIENTE),
        float(cfg.get(CONF_POTENZA_KW, DEFAULT_POTENZA_KW)),
    )
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload the entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

