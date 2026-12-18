"""Sensors for Kilowatt e Banane."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CURRENCY_EURO
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import merged_config
from .calc import compute, current_zone_price, pun_value_to_eur_kwh
from .const import (
    CONF_PUN_ENTITY,
    CONF_TARIFF_TYPE,
    CONF_ZONE,
    DEFAULT_ZONE,
    DOMAIN,
    LOCAL_REFRESH_MINUTES,
    NAME,
    TARIFF_VARIABLE_ENTITY,
    ZONES,
)

EUR_KWH = "€/kWh"


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up the sensors."""
    coordinator = entry.runtime_data
    async_add_entities(
        [
            RealKwhCostSensor(coordinator, entry),
            FixedCostMonthlySensor(coordinator, entry),
            AreraDispatchingSensor(coordinator, entry),
            AreraRegulatedVariableSensor(coordinator, entry),
            ZonalPriceSensor(coordinator, entry),
            CurrentBandSensor(coordinator, entry),
        ]
    )


class KwbSensorBase(CoordinatorEntity, SensorEntity):
    """Base sensor."""

    _attr_has_entity_name = True

    def __init__(self, coordinator, entry: ConfigEntry, key: str) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._key = key
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        zone = merged_config(entry).get(CONF_ZONE, DEFAULT_ZONE)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=f"{NAME} ({ZONES.get(zone, zone)})",
            manufacturer=NAME,
            model="Luce",
            entry_type=DeviceEntryType.SERVICE,
            configuration_url="https://www.kilowattebanane.it/home-assistant",
        )

    @property
    def cfg(self) -> dict[str, Any]:
        return merged_config(self._entry)

    @property
    def payload(self) -> dict[str, Any]:
        return self.coordinator.data or {}

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        # Re-evaluate locally every minute so the 15-min slot / band changes on time.
        self.async_on_remove(
            async_track_time_interval(
                self.hass, self._tick, timedelta(minutes=LOCAL_REFRESH_MINUTES)
            )
        )

    @callback
    def _tick(self, _now) -> None:
        self.async_write_ha_state()


class RealKwhCostSensor(KwbSensorBase):
    """All-in real cost per kWh."""

    _attr_native_unit_of_measurement = EUR_KWH
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 4
    _attr_icon = "mdi:currency-eur"

    def __init__(self, coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry, "real_kwh_cost")

    def _pun_value(self) -> float | None:
        entity_id = self.cfg.get(CONF_PUN_ENTITY)
        if not entity_id:
            return None
        st = self.hass.states.get(entity_id)
        if st is None:
            return None
        return pun_value_to_eur_kwh(st.state, st.attributes.get("unit_of_measurement"))

    def _result(self) -> dict[str, Any]:
        pun = self._pun_value() if self.cfg.get(CONF_TARIFF_TYPE) == TARIFF_VARIABLE_ENTITY else None
        return compute(self.cfg, self.payload, pun)

    @property
    def native_value(self) -> float | None:
        return self._result().get("real_kwh_cost")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        res = self._result()
        fixed = res.pop("fixed", {})
        res["quota_fissa_eur_month"] = fixed.get("eur_month")
        if self.cfg.get(CONF_TARIFF_TYPE) == TARIFF_VARIABLE_ENTITY:
            res["pun_entity_id"] = self.cfg.get(CONF_PUN_ENTITY)
            res["pun_entity_eur_kwh"] = self._pun_value()
        return res

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        entity_id = self.cfg.get(CONF_PUN_ENTITY)
        if self.cfg.get(CONF_TARIFF_TYPE) == TARIFF_VARIABLE_ENTITY and entity_id:
            self.async_on_remove(
                async_track_state_change_event(self.hass, [entity_id], self._pun_changed)
            )

    @callback
    def _pun_changed(self, _event: Event[EventStateChangedData]) -> None:
        self.async_write_ha_state()


class FixedCostMonthlySensor(KwbSensorBase):
    """Fixed charges per month."""

    _attr_native_unit_of_measurement = f"{CURRENCY_EURO}/mese"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 2
    _attr_icon = "mdi:calendar-month"

    def __init__(self, coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry, "fixed_cost_monthly")

    @property
    def native_value(self) -> float | None:
        return compute(self.cfg, self.payload)["fixed"]["eur_month"]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return compute(self.cfg, self.payload)["fixed"]


class AreraDispatchingSensor(KwbSensorBase):
    """ARERA dispatching component."""

    _attr_native_unit_of_measurement = EUR_KWH
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 6
    _attr_icon = "mdi:transmission-tower"

    def __init__(self, coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry, "arera_dispatching")

    @property
    def native_value(self) -> float | None:
        return (self.payload.get("regulated") or {}).get("cdisp_per_kwh")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        reg = self.payload.get("regulated") or {}
        return {
            "dispbt_eur_year": reg.get("dispbt_eur_year"),
            "regulated_as_of": reg.get("as_of"),
        }


class AreraRegulatedVariableSensor(KwbSensorBase):
    """Network + system charges per kWh."""

    _attr_native_unit_of_measurement = EUR_KWH
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 6
    _attr_icon = "mdi:transmission-tower"

    def __init__(self, coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry, "arera_regulated_variable")

    @property
    def native_value(self) -> float | None:
        reg = self.payload.get("regulated") or {}
        if reg.get("rete_per_kwh") is None and reg.get("oneri_per_kwh") is None:
            return None
        return round(float(reg.get("rete_per_kwh") or 0) + float(reg.get("oneri_per_kwh") or 0), 6)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        reg = self.payload.get("regulated") or {}
        return {
            "rete_per_kwh": reg.get("rete_per_kwh"),
            "oneri_per_kwh": reg.get("oneri_per_kwh"),
            "lambda": reg.get("lambda"),
            "accisa_per_kwh": reg.get("accisa_per_kwh"),
            "iva_rate": reg.get("iva_rate"),
            "regulated_as_of": reg.get("as_of"),
        }


def _compact(day: dict[str, Any] | None) -> list[dict[str, Any]]:
    day = day or {}
    return [
        {"start": s.get("start_rome"), "eur_kwh": s.get("eur_kwh"), "fascia": s.get("fascia")}
        for s in (day.get("zone_slots") or [])
    ]


class ZonalPriceSensor(KwbSensorBase):
    """Current zonal day-ahead price, with today/tomorrow slots."""

    _attr_native_unit_of_measurement = EUR_KWH
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 5
    _attr_icon = "mdi:chart-line"

    def __init__(self, coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry, "zonal_price")

    @property
    def native_value(self) -> float | None:
        price, _slot, _src = current_zone_price(self.payload)
        return price

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        prices = self.payload.get("prices") or {}
        today = prices.get("today") or {}
        tomorrow = prices.get("tomorrow") or {}
        _p, slot, src = current_zone_price(self.payload)
        return {
            "zone": prices.get("zone"),
            "zone_name": prices.get("zone_name"),
            "price_source": src,
            "slot_start": slot.get("start_rome") if slot else None,
            "today_date": today.get("date"),
            "today_avg_eur_kwh": today.get("zone_avg_eur_kwh"),
            "tomorrow_available": bool(tomorrow.get("available")),
            "tomorrow_date": tomorrow.get("date"),
            "tomorrow_avg_eur_kwh": tomorrow.get("zone_avg_eur_kwh"),
            "resolution_minutes": today.get("resolution_minutes"),
            "today_slots": _compact(today),
            "tomorrow_slots": _compact(tomorrow),
            "note": "Prezzo zonale day-ahead (non il PUN).",
        }


class CurrentBandSensor(KwbSensorBase):
    """Current ARERA time band."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["F1", "F2", "F3"]
    _attr_icon = "mdi:clock-outline"

    def __init__(self, coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry, "current_band")

    @property
    def native_value(self) -> str | None:
        from .calc import current_fascia

        return current_fascia(self.payload)

