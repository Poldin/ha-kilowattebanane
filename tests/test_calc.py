"""Unit tests for calc.py against the live KWB Home Assistant endpoint."""

import importlib.util
import json
import os
import sys
import urllib.request
from datetime import datetime, timezone

import pytest

HERE = os.path.dirname(__file__)
CALC_PATH = os.path.join(HERE, "..", "custom_components", "kilowattebanane", "calc.py")
spec = importlib.util.spec_from_file_location("kwb_calc", CALC_PATH)
calc = importlib.util.module_from_spec(spec)
sys.modules["kwb_calc"] = calc
spec.loader.exec_module(calc)

LIVE_URL = "https://www.kilowattebanane.it/api/ha/electricity?zone=NORD"
FIXTURE = os.path.join(HERE, "fixtures", "ha_electricity_nord.json")


def _fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "ha-kilowattebanane-tests"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


@pytest.fixture(scope="module")
def live():
    try:
        data = _fetch(LIVE_URL)
    except Exception as err:  # network unavailable: use saved fixture
        if not os.path.exists(FIXTURE):
            pytest.skip(f"live API unreachable and no fixture: {err}")
        with open(FIXTURE) as f:
            data = json.load(f)
    return data


def _rome_now_from(payload):
    # Use the API's own "now" so slot selection is deterministic for the payload.
    return datetime.fromisoformat(payload["fascia_now_at_rome"])


def test_payload_shape(live):
    reg = live["regulated"]
    for k in (
        "rete_fixed_eur_year", "rete_per_kw_year", "rete_per_kwh", "oneri_fixed_eur_year",
        "oneri_per_kw_year", "oneri_per_kwh", "cdisp_per_kwh", "dispbt_eur_year",
        "accisa_per_kwh", "iva_rate", "lambda",
    ):
        assert isinstance(reg[k], (int, float)), k
    assert live["fascia_now"] in ("F1", "F2", "F3")
    assert live["prices"]["zone"] == "NORD"
    assert "zone_slots" in live["prices"]["today"]
    assert "tomorrow" in live["prices"]


def test_current_slot_matches_now(live):
    now = _rome_now_from(live)
    slot = calc.current_slot(live, now)
    today = live["prices"]["today"]
    if today.get("available") and today.get("zone_slots"):
        assert slot is not None
        start = datetime.fromisoformat(slot["start_utc"].replace("Z", "+00:00"))
        assert start <= now.astimezone(timezone.utc)
        assert (now.astimezone(timezone.utc) - start).total_seconds() < 15 * 60
        price, s2, src = calc.current_zone_price(live, now)
        assert src == "slot" and price == slot["eur_kwh"]


def test_fixed_mono_formula(live):
    reg = live["regulated"]
    cfg = {
        "tariff_type": "fixed_mono", "price_mono": 0.12, "fixed_fee_eur_year": 96,
        "potenza_kw": 3, "vendor_disp_eur_kwh": 0, "include_accisa": True, "include_iva": True,
    }
    r = calc.compute(cfg, live, now=_rome_now_from(live))
    base = 0.12
    ewl = base * (1 + reg["lambda"])
    net = ewl + reg["cdisp_per_kwh"] + reg["rete_per_kwh"] + reg["oneri_per_kwh"] + reg["accisa_per_kwh"]
    expected = net * (1 + reg["iva_rate"])
    assert r["real_kwh_cost"] == pytest.approx(expected, abs=1e-6)
    assert r["energy_with_losses_eur_kwh"] == pytest.approx(ewl, abs=1e-6)
    fy = (96 + reg["rete_fixed_eur_year"] + reg["rete_per_kw_year"] * 3 + reg["oneri_fixed_eur_year"]
          + reg["oneri_per_kw_year"] * 3 + reg["dispbt_eur_year"]) * (1 + reg["iva_rate"])
    assert r["fixed"]["eur_year"] == pytest.approx(fy, abs=1e-4)
    assert r["fixed"]["eur_month"] == pytest.approx(fy / 12, abs=1e-4)
    assert r["fixed"]["eur_day"] == pytest.approx(fy / 365, abs=1e-5)
    print("fixed_mono real €/kWh:", r["real_kwh_cost"], "fixed €/month:", r["fixed"]["eur_month"])


def test_fixed_fasce_uses_current_band(live):
    now = _rome_now_from(live)
    cfg = {"tariff_type": "fixed_fasce", "price_f1": 0.20, "price_f2": 0.15, "price_f3": 0.10, "potenza_kw": 3}
    r = calc.compute(cfg, live, now=now)
    band = calc.current_fascia(live, now)
    assert r["energy_base_eur_kwh"] == {"F1": 0.20, "F2": 0.15, "F3": 0.10}[band]


def test_variable_zone(live):
    now = _rome_now_from(live)
    reg = live["regulated"]
    cfg = {"tariff_type": "variable_zone", "spread": 0.01, "potenza_kw": 3}
    r = calc.compute(cfg, live, now=now)
    price, _, _ = calc.current_zone_price(live, now)
    assert r["energy_base_eur_kwh"] == pytest.approx(price + 0.01, abs=1e-6)
    exp = ((price + 0.01) * (1 + reg["lambda"]) + reg["cdisp_per_kwh"] + reg["rete_per_kwh"]
           + reg["oneri_per_kwh"] + reg["accisa_per_kwh"]) * (1 + reg["iva_rate"])
    assert r["real_kwh_cost"] == pytest.approx(exp, abs=1e-6)
    print("variable_zone real €/kWh:", r["real_kwh_cost"])


def test_variable_entity_and_vendor_disp(live):
    reg = live["regulated"]
    cfg = {"tariff_type": "variable_entity", "spread": 0.008, "vendor_disp_eur_kwh": 0.02,
           "potenza_kw": 3, "fixed_fee_eur_year": 72}
    r = calc.compute(cfg, live, pun_entity_value=0.13, now=_rome_now_from(live))
    exp = ((0.13 + 0.008) * (1 + reg["lambda"]) + 0.02 + reg["rete_per_kwh"]
           + reg["oneri_per_kwh"] + reg["accisa_per_kwh"]) * (1 + reg["iva_rate"])
    assert r["real_kwh_cost"] == pytest.approx(exp, abs=1e-6)
    assert r["dispacciamento_fonte"] == "venditore"
    fy = (72 + reg["rete_fixed_eur_year"] + reg["rete_per_kw_year"] * 3 + reg["oneri_fixed_eur_year"]
          + reg["oneri_per_kw_year"] * 3) * (1 + reg["iva_rate"])
    assert r["fixed"]["eur_year"] == pytest.approx(fy, abs=1e-4)
    missing = calc.compute(cfg, live, pun_entity_value=None)
    assert missing["real_kwh_cost"] is None


def test_exclude_taxes(live):
    reg = live["regulated"]
    cfg = {"tariff_type": "fixed_mono", "price_mono": 0.12, "include_accisa": False, "include_iva": False}
    r = calc.compute(cfg, live)
    exp = 0.12 * (1 + reg["lambda"]) + reg["cdisp_per_kwh"] + reg["rete_per_kwh"] + reg["oneri_per_kwh"]
    assert r["real_kwh_cost"] == pytest.approx(exp, abs=1e-6)


def test_pun_units():
    assert calc.pun_value_to_eur_kwh("0.1234", "€/kWh") == pytest.approx(0.1234)
    assert calc.pun_value_to_eur_kwh("123.4", "€/MWh") == pytest.approx(0.1234)
    assert calc.pun_value_to_eur_kwh("12.34", "c€/kWh") == pytest.approx(0.1234)
    assert calc.pun_value_to_eur_kwh("unavailable", "€/kWh") is None


def _offer(cod):
    try:
        return _fetch(LIVE_URL + "&cod_offerta=" + cod)
    except Exception as err:
        pytest.skip(f"live API unreachable: {err}")


def test_prefill_fixed_fasce_offer():
    d = _offer("029332ESFFL02XXPREMCONSUPFIXADP2")
    assert "offer_found" in d
    if not d["offer_found"]:
        pytest.skip("offer no longer active")
    p = calc.prefill_from_offer(d["offer"])
    assert p["tariff_type"] == "fixed_fasce"
    assert p["price_f1"] == p["price_f2"] == p["price_f3"]
    assert "fixed_fee_eur_year" in p


def test_prefill_fixed_mono_offer():
    d = _offer("029748ESFML01XX261201LD10X000000")
    if not d["offer_found"]:
        pytest.skip("offer no longer active")
    p = calc.prefill_from_offer(d["offer"])
    assert p["tariff_type"] == "fixed_mono"
    assert p["price_mono"] == pytest.approx(d["offer"]["prezzi_eur_kwh"]["f0"]["fisso"])


def test_prefill_variable_offer():
    d = _offer("001715ESVFL01XXLUCECASAWEBVARIAB")
    if not d["offer_found"]:
        pytest.skip("offer no longer active")
    p = calc.prefill_from_offer(d["offer"])
    assert p["tariff_type"] == "variable_zone"
    assert p["spread"] == pytest.approx(0.005)


def test_offer_not_found_is_clean():
    d = _offer("NOPE123")
    assert d["offer_found"] is False and d["offer"] is None
    assert calc.prefill_from_offer(d["offer"]) == {}

