"""Regression tests: a second contract must never replace an existing one."""

from __future__ import annotations

import asyncio
import sys
import types
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _install_ha_stubs() -> None:
    """Provide the Home Assistant imports used by the integration package."""
    if "homeassistant.config_entries" in sys.modules:
        return

    sys.modules.setdefault("homeassistant", types.ModuleType("homeassistant"))

    config_entries = types.ModuleType("homeassistant.config_entries")

    class ConfigEntry:
        def __init__(self, **kwargs: Any) -> None:
            self.__dict__.update(kwargs)

    class ConfigFlow:
        VERSION = 1

        def __init_subclass__(cls, *, domain: str | None = None, **kwargs: Any) -> None:
            super().__init_subclass__(**kwargs)
            if domain is not None:
                cls.domain = domain

        def __init__(self) -> None:
            self.unique_id: str | None = None
            self.hass = MagicMock()

        async def async_set_unique_id(
            self, unique_id: str, *, raise_on_progress: bool = True
        ) -> None:
            self.unique_id = unique_id

        def async_create_entry(self, *, title: str, data: dict[str, Any], **_: Any) -> dict[str, Any]:
            return {
                "type": "create_entry",
                "title": title,
                "data": data,
                "unique_id": getattr(self, "unique_id", None),
            }

        def async_show_form(self, **kwargs: Any) -> dict[str, Any]:
            return {"type": "form", **kwargs}

        def async_abort(self, *, reason: str, **_: Any) -> dict[str, Any]:
            return {"type": "abort", "reason": reason}

    class OptionsFlow:
        def __init__(self) -> None:
            self.hass = MagicMock()
            self.config_entry = None

        def async_create_entry(self, *, title: str, data: dict[str, Any]) -> dict[str, Any]:
            return {"type": "create_entry", "title": title, "data": data}

        def async_show_form(self, **kwargs: Any) -> dict[str, Any]:
            return {"type": "form", **kwargs}

    config_entries.ConfigEntry = ConfigEntry
    config_entries.ConfigFlow = ConfigFlow
    config_entries.ConfigFlowResult = dict
    config_entries.OptionsFlow = OptionsFlow
    sys.modules["homeassistant.config_entries"] = config_entries

    core = types.ModuleType("homeassistant.core")
    core.callback = lambda func: func
    core.HomeAssistant = object
    core.Event = object
    core.EventStateChangedData = object
    sys.modules["homeassistant.core"] = core

    const = types.ModuleType("homeassistant.const")

    class Platform:
        SENSOR = "sensor"

    const.Platform = Platform
    const.CURRENCY_EURO = "EUR"
    sys.modules["homeassistant.const"] = const

    sys.modules.setdefault("homeassistant.helpers", types.ModuleType("homeassistant.helpers"))

    selector = types.ModuleType("homeassistant.helpers.selector")

    class _Selector:
        def __init__(self, config: Any = None) -> None:
            self.config = config

        def __call__(self, value: Any) -> Any:
            return value

    class _Config:
        def __init__(self, **kwargs: Any) -> None:
            self.__dict__.update(kwargs)

    selector.SelectSelector = _Selector
    selector.SelectSelectorConfig = _Config
    selector.SelectSelectorMode = type("SelectSelectorMode", (), {"DROPDOWN": "dropdown", "LIST": "list"})
    selector.NumberSelector = _Selector
    selector.NumberSelectorConfig = _Config
    selector.NumberSelectorMode = type("NumberSelectorMode", (), {"BOX": "box", "SLIDER": "slider"})
    selector.TextSelector = _Selector
    selector.EntitySelector = _Selector
    selector.EntitySelectorConfig = _Config
    selector.BooleanSelector = _Selector
    sys.modules["homeassistant.helpers.selector"] = selector

    aiohttp_client = types.ModuleType("homeassistant.helpers.aiohttp_client")
    aiohttp_client.async_get_clientsession = lambda hass: MagicMock()
    sys.modules["homeassistant.helpers.aiohttp_client"] = aiohttp_client

    update_coordinator = types.ModuleType("homeassistant.helpers.update_coordinator")

    class DataUpdateCoordinator:
        def __class_getitem__(cls, item: Any) -> type:
            return cls

        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

    class CoordinatorEntity:
        def __init__(self, coordinator: Any) -> None:
            self.coordinator = coordinator

    update_coordinator.DataUpdateCoordinator = DataUpdateCoordinator
    update_coordinator.CoordinatorEntity = CoordinatorEntity
    update_coordinator.UpdateFailed = type("UpdateFailed", (Exception,), {})
    sys.modules["homeassistant.helpers.update_coordinator"] = update_coordinator

    sys.modules.setdefault("homeassistant.components", types.ModuleType("homeassistant.components"))
    sensor_mod = types.ModuleType("homeassistant.components.sensor")
    sensor_mod.SensorDeviceClass = type("SensorDeviceClass", (), {"ENUM": "enum"})
    sensor_mod.SensorEntity = object
    sensor_mod.SensorStateClass = type("SensorStateClass", (), {"MEASUREMENT": "measurement"})
    sys.modules["homeassistant.components.sensor"] = sensor_mod

    device_registry = types.ModuleType("homeassistant.helpers.device_registry")
    device_registry.DeviceEntryType = type("DeviceEntryType", (), {"SERVICE": "service"})
    device_registry.DeviceInfo = dict
    sys.modules["homeassistant.helpers.device_registry"] = device_registry

    entity_platform = types.ModuleType("homeassistant.helpers.entity_platform")
    entity_platform.AddEntitiesCallback = object
    sys.modules["homeassistant.helpers.entity_platform"] = entity_platform

    event = types.ModuleType("homeassistant.helpers.event")
    event.async_track_state_change_event = lambda *args, **kwargs: None
    event.async_track_time_interval = lambda *args, **kwargs: None
    sys.modules["homeassistant.helpers.event"] = event


_install_ha_stubs()

from custom_components.kilowattebanane.config_flow import KwbConfigFlow, KwbOptionsFlow  # noqa: E402


USER_INPUT = {
    "zone": "nord",
    "cliente": "domestico_residente",
    "potenza_kw": 3.0,
}


def _tariff(**overrides: Any) -> dict[str, Any]:
    data = {
        "tariff_type": "fixed_mono",
        "price_mono": 0.12,
        "fixed_fee_eur_year": 96.0,
        "vendor_disp_eur_kwh": 0.0,
        "include_accisa": True,
        "include_iva": True,
        "pun_coefficiente": 1.0,
        "quota_potenza_eur_kw_year": 0.0,
    }
    data.update(overrides)
    return data


@dataclass
class FakeEntry:
    entry_id: str
    title: str
    data: dict[str, Any]
    unique_id: str | None
    options: dict[str, Any] = field(default_factory=dict)


class EntryStore:
    """Minimal stand-in for Home Assistant's config-entry registry.

    Creating an entry whose unique ID already exists removes the previous entry,
    matching the Home Assistant behaviour that silently replaced contracts.
    """

    def __init__(self) -> None:
        self.entries: list[FakeEntry] = []
        self._next_id = 0

    def add_existing(self, entry: FakeEntry) -> FakeEntry:
        self.entries.append(entry)
        return entry

    def finish_flow(self, result: dict[str, Any]) -> FakeEntry:
        unique_id = result.get("unique_id")
        if unique_id is not None:
            self.entries = [entry for entry in self.entries if entry.unique_id != unique_id]
        self._next_id += 1
        entry = FakeEntry(
            entry_id=f"entry-{self._next_id}",
            title=result["title"],
            data=dict(result["data"]),
            unique_id=unique_id,
        )
        self.entries.append(entry)
        return entry

    def by_id(self, entry_id: str) -> FakeEntry:
        return next(entry for entry in self.entries if entry.entry_id == entry_id)


async def _add_contract(
    store: EntryStore, user_input: dict[str, Any], tariff_input: dict[str, Any]
) -> FakeEntry:
    flow = KwbConfigFlow()
    user_result = await flow.async_step_user(user_input)
    assert user_result["type"] == "form"
    assert user_result["step_id"] == "tariff"
    tariff_result = await flow.async_step_tariff(tariff_input)
    assert tariff_result["type"] == "create_entry", tariff_result
    return store.finish_flow(tariff_result)


def test_second_contract_with_same_zone_cliente_tariff_keeps_the_first() -> None:
    """Two offers can share zone, customer type and tariff type."""

    async def run() -> None:
        store = EntryStore()
        first = await _add_contract(store, USER_INPUT, _tariff(price_mono=0.12, fixed_fee_eur_year=96.0))
        second = await _add_contract(
            store,
            {**USER_INPUT, "potenza_kw": 4.5},
            _tariff(price_mono=0.18, fixed_fee_eur_year=120.0),
        )

        assert len(store.entries) == 2
        kept = store.by_id(first.entry_id)
        assert kept.data["price_mono"] == 0.12
        assert kept.data["fixed_fee_eur_year"] == 96.0
        assert kept.data["potenza_kw"] == 3.0
        assert second.entry_id != first.entry_id
        assert second.data["price_mono"] == 0.18
        assert second.data["potenza_kw"] == 4.5
        assert first.unique_id is None
        assert second.unique_id is None

    asyncio.run(run())


def test_existing_entry_with_stored_unique_id_keeps_working() -> None:
    """Entries created by 0.1.0 keep their unique ID and are not replaced."""

    async def run() -> None:
        store = EntryStore()
        legacy = store.add_existing(
            FakeEntry(
                entry_id="legacy-entry",
                title="Kilowatt e Banane (Nord)",
                data={**USER_INPUT, **_tariff(price_mono=0.11)},
                unique_id="nord_domestico_residente_fixed_mono",
            )
        )

        added = await _add_contract(store, USER_INPUT, _tariff(price_mono=0.19))

        assert store.by_id("legacy-entry") is legacy
        assert legacy.unique_id == "nord_domestico_residente_fixed_mono"
        assert legacy.data["price_mono"] == 0.11
        assert added.entry_id != legacy.entry_id
        assert added.data["price_mono"] == 0.19
        assert len(store.entries) == 2

        options = KwbOptionsFlow(legacy)
        shown = await options.async_step_init()
        assert shown["type"] == "form"
        updated = await options.async_step_init(
            {
                **USER_INPUT,
                **_tariff(price_mono=0.13),
            }
        )
        assert updated["type"] == "create_entry"
        legacy.options = updated["data"]
        assert store.by_id("legacy-entry").options["price_mono"] == 0.13
        assert store.by_id(added.entry_id).data["price_mono"] == 0.19

    asyncio.run(run())


def test_options_flow_does_not_assign_or_collide_unique_ids() -> None:
    """Editing zone or tariff on one contract leaves the other contract alone."""

    async def run() -> None:
        store = EntryStore()
        first = await _add_contract(store, USER_INPUT, _tariff(price_mono=0.12))
        second = await _add_contract(store, USER_INPUT, _tariff(price_mono=0.18))

        options = KwbOptionsFlow(first)
        result = await options.async_step_init(
            {
                "zone": "sud",
                "cliente": "domestico_residente",
                "potenza_kw": 3.0,
                **_tariff(price_mono=0.14),
            }
        )
        assert result["type"] == "create_entry"
        assert "unique_id" not in result
        first.options = result["data"]

        assert len(store.entries) == 2
        assert store.by_id(first.entry_id).options["zone"] == "sud"
        assert store.by_id(first.entry_id).options["price_mono"] == 0.14
        assert store.by_id(second.entry_id).data["price_mono"] == 0.18
        assert store.by_id(second.entry_id).data["zone"] == "nord"

    asyncio.run(run())
