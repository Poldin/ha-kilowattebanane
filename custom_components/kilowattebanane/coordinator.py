"""Data update coordinator: polls the public KWB Home Assistant endpoint."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from aiohttp import ClientTimeout
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import API_URL, DOMAIN, UPDATE_INTERVAL_MINUTES

_LOGGER = logging.getLogger(__name__)


class KwbCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Fetch regulated ARERA components and zonal day-ahead prices from KWB."""

    def __init__(self, hass: HomeAssistant, zone: str, cliente: str, potenza_kw: float) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(minutes=UPDATE_INTERVAL_MINUTES),
        )
        self.params = {"zone": zone.upper(), "cliente": cliente, "potenza_kw": str(potenza_kw)}  # API expects NORD, CNOR, ...

    async def _async_update_data(self) -> dict[str, Any]:
        session = async_get_clientsession(self.hass)
        try:
            async with session.get(API_URL, params=self.params, timeout=30) as resp:
                if resp.status != 200:
                    raise UpdateFailed(f"KWB API HTTP {resp.status}")
                data = await resp.json(content_type=None)
        except UpdateFailed:
            raise
        except Exception as err:  # noqa: BLE001
            raise UpdateFailed(f"Errore nel contattare KWB: {err}") from err
        if not isinstance(data, dict) or "regulated" not in data:
            raise UpdateFailed("Risposta KWB non valida")
        return data

