"""Config flow for Kilowatt e Banane."""

from __future__ import annotations

import logging
import re
from typing import Any

import voluptuous as vol
from aiohttp import ClientTimeout

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .calc import prefill_from_offer
from .const import (
    API_URL,
    CLIENTI,
    CONF_CLIENTE,
    CONF_COD_OFFERTA,
    CONF_FIXED_FEE,
    CONF_INCLUDE_ACCISA,
    CONF_INCLUDE_IVA,
    CONF_POTENZA_KW,
    CONF_PRICE_F1,
    CONF_PRICE_F2,
    CONF_PRICE_F3,
    CONF_PRICE_MONO,
    CONF_PUN_COEFF,
    CONF_PUN_ENTITY,
    CONF_QUOTA_POTENZA,
    CONF_SPREAD,
    CONF_TARIFF_TYPE,
    CONF_VENDOR_DISP,
    CONF_ZONE,
    DEFAULT_CLIENTE,
    DEFAULT_POTENZA_KW,
    DEFAULT_ZONE,
    DOMAIN,
    TARIFF_FIXED_FASCE,
    TARIFF_FIXED_MONO,
    TARIFF_TYPES,
    TARIFF_VARIABLE_ENTITY,
    ZONES,
)

_LOGGER = logging.getLogger(__name__)
COD_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")

PRICE_FIELDS = (CONF_PRICE_MONO, CONF_PRICE_F1, CONF_PRICE_F2, CONF_PRICE_F3, CONF_SPREAD)


def _select(options: list[str], translation_key: str) -> selector.SelectSelector:
    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=options,
            translation_key=translation_key,
            mode=selector.SelectSelectorMode.DROPDOWN,
        )
    )


def _number(unit: str, step: float = 0.000001, minimum: float = 0.0) -> selector.NumberSelector:
    return selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=minimum,
            max=100000,
            step=step,
            mode=selector.NumberSelectorMode.BOX,
            unit_of_measurement=unit,
        )
    )


def _user_schema(defaults: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_ZONE, default=defaults.get(CONF_ZONE, DEFAULT_ZONE)): _select(
                list(ZONES), "zone"
            ),
            vol.Required(CONF_CLIENTE, default=defaults.get(CONF_CLIENTE, DEFAULT_CLIENTE)): _select(
                list(CLIENTI), "cliente"
            ),
            vol.Required(
                CONF_POTENZA_KW, default=defaults.get(CONF_POTENZA_KW, DEFAULT_POTENZA_KW)
            ): _number("kW", 0.1, 0.1),
            vol.Optional(
                CONF_COD_OFFERTA,
                description={"suggested_value": defaults.get(CONF_COD_OFFERTA)},
            ): selector.TextSelector(),
        }
    )


def _tariff_schema(defaults: dict[str, Any], include_location: bool = False) -> vol.Schema:
    schema: dict[Any, Any] = {}
    if include_location:
        schema[vol.Required(CONF_ZONE, default=defaults.get(CONF_ZONE, DEFAULT_ZONE))] = _select(
            list(ZONES), "zone"
        )
        schema[
            vol.Required(CONF_CLIENTE, default=defaults.get(CONF_CLIENTE, DEFAULT_CLIENTE))
        ] = _select(list(CLIENTI), "cliente")
        schema[
            vol.Required(CONF_POTENZA_KW, default=defaults.get(CONF_POTENZA_KW, DEFAULT_POTENZA_KW))
        ] = _number("kW", 0.1, 0.1)

    schema[
        vol.Required(CONF_TARIFF_TYPE, default=defaults.get(CONF_TARIFF_TYPE, TARIFF_FIXED_MONO))
    ] = _select(TARIFF_TYPES, "tariff_type")
    for field, unit in (
        (CONF_PRICE_MONO, "EUR/kWh"),
        (CONF_PRICE_F1, "EUR/kWh"),
        (CONF_PRICE_F2, "EUR/kWh"),
        (CONF_PRICE_F3, "EUR/kWh"),
        (CONF_SPREAD, "EUR/kWh"),
    ):
        schema[vol.Optional(field, description={"suggested_value": defaults.get(field)})] = _number(
            unit, 0.000001, -1.0
        )
    schema[
        vol.Required(CONF_FIXED_FEE, default=defaults.get(CONF_FIXED_FEE, 0.0))
    ] = _number("EUR/anno", 0.01)
    schema[
        vol.Required(CONF_VENDOR_DISP, default=defaults.get(CONF_VENDOR_DISP, 0.0))
    ] = _number("EUR/kWh")
    schema[
        vol.Optional(CONF_PUN_ENTITY, description={"suggested_value": defaults.get(CONF_PUN_ENTITY)})
    ] = selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor"))
    schema[
        vol.Required(CONF_INCLUDE_ACCISA, default=defaults.get(CONF_INCLUDE_ACCISA, True))
    ] = selector.BooleanSelector()
    schema[
        vol.Required(CONF_INCLUDE_IVA, default=defaults.get(CONF_INCLUDE_IVA, True))
    ] = selector.BooleanSelector()
    schema[
        vol.Optional(CONF_PUN_COEFF, default=defaults.get(CONF_PUN_COEFF, 1.0))
    ] = _number("", 0.0001, 0.0)
    schema[
        vol.Optional(CONF_QUOTA_POTENZA, default=defaults.get(CONF_QUOTA_POTENZA, 0.0))
    ] = _number("EUR/kW/anno", 0.01)
    return vol.Schema(schema)


def _validate_tariff(user_input: dict[str, Any]) -> dict[str, str]:
    errors: dict[str, str] = {}
    t = user_input.get(CONF_TARIFF_TYPE, TARIFF_FIXED_MONO)
    if t == TARIFF_FIXED_MONO and user_input.get(CONF_PRICE_MONO) is None:
        errors[CONF_PRICE_MONO] = "required_price_mono"
    if t == TARIFF_FIXED_FASCE and any(
        user_input.get(f) is None for f in (CONF_PRICE_F1, CONF_PRICE_F2, CONF_PRICE_F3)
    ):
        errors["base"] = "required_fasce"
    if t == TARIFF_VARIABLE_ENTITY and not user_input.get(CONF_PUN_ENTITY):
        errors[CONF_PUN_ENTITY] = "required_pun_entity"
    return errors


class KwbConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the UI config flow."""

    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}
        self._prefill: dict[str, Any] = {}
        self._note: str = ""

    async def _fetch_offer(self, cod: str) -> tuple[dict[str, Any] | None, bool]:
        """Return (offer, reachable)."""
        session = async_get_clientsession(self.hass)
        try:
            async with session.get(
                API_URL,
                params={
                    "zone": str(self._data.get(CONF_ZONE, DEFAULT_ZONE)).upper(),
                    "cliente": self._data.get(CONF_CLIENTE, DEFAULT_CLIENTE),
                    "potenza_kw": str(self._data.get(CONF_POTENZA_KW, DEFAULT_POTENZA_KW)),
                    "cod_offerta": cod,
                },
                timeout=ClientTimeout(total=30),
            ) as resp:
                if resp.status != 200:
                    return None, False
                payload = await resp.json(content_type=None)
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("KWB offer lookup failed: %s", err)
            return None, False
        return payload.get("offer"), True

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            self._data = dict(user_input)
            cod = (user_input.get(CONF_COD_OFFERTA) or "").strip()
            self._prefill = {}
            self._note = ""
            if cod and not COD_RE.match(cod):
                errors[CONF_COD_OFFERTA] = "invalid_cod_offerta"
            else:
                if cod:
                    self._data[CONF_COD_OFFERTA] = cod.upper()
                    offer, reachable = await self._fetch_offer(cod)
                    if offer:
                        self._prefill = prefill_from_offer(offer)
                        nome = offer.get("nome") or cod.upper()
                        forn = offer.get("fornitore") or ""
                        self._note = f"Offerta trovata: {nome} {('(' + forn + ')') if forn else ''}. Controlla i valori precompilati."
                    elif reachable:
                        self._note = (
                            f"Codice offerta {cod.upper()} non trovato tra le offerte attive: "
                            "inserisci a mano i parametri del contratto."
                        )
                    else:
                        self._note = "KWB non raggiungibile per la ricerca dell'offerta: inserisci i parametri a mano."
                if not errors:
                    return await self.async_step_tariff()
        return self.async_show_form(
            step_id="user", data_schema=_user_schema(user_input or {}), errors=errors
        )

    async def async_step_tariff(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate_tariff(user_input)
            if not errors:
                data = {**self._data, **user_input}
                zone = data.get(CONF_ZONE, DEFAULT_ZONE)
                await self.async_set_unique_id(f"{zone}_{data.get(CONF_CLIENTE, DEFAULT_CLIENTE)}_{data.get(CONF_TARIFF_TYPE)}")
                return self.async_create_entry(
                    title=f"Kilowatt e Banane ({ZONES.get(zone, zone)})", data=data
                )
        defaults = {**self._prefill, **(user_input or {})}
        return self.async_show_form(
            step_id="tariff",
            data_schema=_tariff_schema(defaults),
            errors=errors,
            description_placeholders={"note": self._note or "Inserisci i parametri del tuo contratto dalla bolletta."},
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return KwbOptionsFlow(config_entry)


class KwbOptionsFlow(OptionsFlow):
    """Edit any parameter later."""

    def __init__(self, config_entry: ConfigEntry | None = None) -> None:
        self._entry_override = config_entry

    @property
    def _entry(self) -> ConfigEntry:
        if self._entry_override is not None:
            return self._entry_override
        return self.config_entry

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        current = {**self._entry.data, **self._entry.options}
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate_tariff(user_input)
            if not errors:
                cleaned = {k: v for k, v in user_input.items() if v is not None}
                # Keep values not shown / cleared intentionally: pun entity may be removed.
                merged = {**current, **cleaned}
                if CONF_PUN_ENTITY not in user_input:
                    merged.pop(CONF_PUN_ENTITY, None)
                return self.async_create_entry(title="", data=merged)
        return self.async_show_form(
            step_id="init",
            data_schema=_tariff_schema({**current, **(user_input or {})}, include_location=True),
            errors=errors,
        )

