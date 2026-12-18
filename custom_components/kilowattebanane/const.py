"""Constants for the Kilowatt e Banane integration."""

from __future__ import annotations

DOMAIN = "kilowattebanane"
NAME = "Kilowatt e Banane"
API_URL = "https://www.kilowattebanane.it/api/ha/electricity"
UPDATE_INTERVAL_MINUTES = 15
LOCAL_REFRESH_MINUTES = 1

ZONES = {
    "nord": "Nord",
    "cnor": "Centro-Nord",
    "csud": "Centro-Sud",
    "sud": "Sud",
    "sici": "Sicilia",
    "sard": "Sardegna",
    "cala": "Calabria",
}
DEFAULT_ZONE = "nord"

CLIENTI = {
    "domestico_residente": "Domestico residente",
    "domestico_non_residente": "Domestico non residente",
}
DEFAULT_CLIENTE = "domestico_residente"

TARIFF_FIXED_MONO = "fixed_mono"
TARIFF_FIXED_FASCE = "fixed_fasce"
TARIFF_VARIABLE_ZONE = "variable_zone"
TARIFF_VARIABLE_ENTITY = "variable_entity"
TARIFF_TYPES = [TARIFF_FIXED_MONO, TARIFF_FIXED_FASCE, TARIFF_VARIABLE_ZONE, TARIFF_VARIABLE_ENTITY]

CONF_ZONE = "zone"
CONF_CLIENTE = "cliente"
CONF_POTENZA_KW = "potenza_kw"
CONF_COD_OFFERTA = "cod_offerta"
CONF_TARIFF_TYPE = "tariff_type"
CONF_PRICE_MONO = "price_mono"
CONF_PRICE_F1 = "price_f1"
CONF_PRICE_F2 = "price_f2"
CONF_PRICE_F3 = "price_f3"
CONF_SPREAD = "spread"
CONF_FIXED_FEE = "fixed_fee_eur_year"
CONF_VENDOR_DISP = "vendor_disp_eur_kwh"
CONF_PUN_ENTITY = "pun_entity_id"
CONF_INCLUDE_ACCISA = "include_accisa"
CONF_INCLUDE_IVA = "include_iva"
CONF_PUN_COEFF = "pun_coefficiente"
CONF_QUOTA_POTENZA = "quota_potenza_eur_kw_year"

DEFAULT_POTENZA_KW = 3.0

