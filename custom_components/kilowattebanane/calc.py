"""Pure-Python cost calculation for Kilowatt e Banane (no Home Assistant dependency).

Field names follow the production payload of GET https://www.kilowattebanane.it/api/ha/electricity.
All prices in EUR/kWh. Vendor energy prices/spreads are before network losses (lambda).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

TARIFF_FIXED_MONO = "fixed_mono"
TARIFF_FIXED_FASCE = "fixed_fasce"
TARIFF_VARIABLE_ZONE = "variable_zone"
TARIFF_VARIABLE_ENTITY = "variable_entity"
TARIFF_TYPES = (TARIFF_FIXED_MONO, TARIFF_FIXED_FASCE, TARIFF_VARIABLE_ZONE, TARIFF_VARIABLE_ENTITY)

FASCE = ("F1", "F2", "F3")


def _num(value: Any, default: float = 0.0) -> float:
    """Convert to float; None / invalid -> default."""
    if value is None or isinstance(value, bool):
        return default
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    if out != out:  # NaN
        return default
    return out


def _opt_num(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return None if out != out else out


def _parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def current_slot(payload: dict[str, Any], now: datetime | None = None) -> dict[str, Any] | None:
    """Return the slot of prices.today.zone_slots containing now (UTC comparison)."""
    if now is None:
        now = datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    today = (payload.get("prices") or {}).get("today") or {}
    slots = today.get("zone_slots") or []
    res_min = _num(today.get("resolution_minutes"), 15.0) or 15.0
    best: dict[str, Any] | None = None
    best_start: datetime | None = None
    for slot in slots:
        start = _parse_ts(slot.get("start_utc"))
        if start is None or start > now:
            continue
        if best_start is None or start > best_start:
            best, best_start = slot, start
    if best is None or best_start is None:
        return None
    # Stale slot (older than two slot lengths, e.g. yesterday's data) -> ignore.
    if (now - best_start).total_seconds() >= res_min * 60 * 2:
        return None
    return best


def current_zone_price(
    payload: dict[str, Any], now: datetime | None = None
) -> tuple[float | None, dict[str, Any] | None, str]:
    """(price, slot, source) for the current zonal price; falls back to today's average."""
    slot = current_slot(payload, now)
    if slot is not None and _opt_num(slot.get("eur_kwh")) is not None:
        return float(slot["eur_kwh"]), slot, "slot"
    today = (payload.get("prices") or {}).get("today") or {}
    avg = _opt_num(today.get("zone_avg_eur_kwh"))
    if avg is not None:
        return avg, None, "today_avg"
    return None, None, "unavailable"


def current_fascia(payload: dict[str, Any], now: datetime | None = None) -> str | None:
    """Current ARERA band: from the current slot if present, else fascia_now from the API."""
    slot = current_slot(payload, now)
    if slot is not None and slot.get("fascia") in FASCE:
        return slot["fascia"]
    f = payload.get("fascia_now")
    return f if f in FASCE else None


def energy_base(
    cfg: dict[str, Any],
    payload: dict[str, Any],
    fascia: str | None,
    pun_entity_value: float | None,
    now: datetime | None = None,
) -> tuple[float | None, str]:
    """Vendor energy price before losses, and a label of where it comes from."""
    tariff = cfg.get("tariff_type", TARIFF_FIXED_MONO)
    if tariff == TARIFF_FIXED_MONO:
        return _num(cfg.get("price_mono")), "price_mono"
    if tariff == TARIFF_FIXED_FASCE:
        key = {"F1": "price_f1", "F2": "price_f2", "F3": "price_f3"}.get(fascia or "", "price_f1")
        val = cfg.get(key)
        if val is None:  # fall back to any configured band price
            for k in ("price_f1", "price_f2", "price_f3", "price_mono"):
                if cfg.get(k) is not None:
                    val = cfg.get(k)
                    key = k
                    break
        return _num(val), key
    spread = _num(cfg.get("spread"))
    coeff = _num(cfg.get("pun_coefficiente"), 1.0) or 1.0
    if tariff == TARIFF_VARIABLE_ZONE:
        price, _slot, src = current_zone_price(payload, now)
        if price is None:
            return None, "zone_unavailable"
        return coeff * price + spread, "zone_" + src
    if tariff == TARIFF_VARIABLE_ENTITY:
        if pun_entity_value is None:
            return None, "pun_entity_unavailable"
        return coeff * pun_entity_value + spread, "pun_entity"
    return _num(cfg.get("price_mono")), "price_mono"


def compute(
    cfg: dict[str, Any],
    payload: dict[str, Any],
    pun_entity_value: float | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Compute the all-in real cost and fixed cost. Returns a breakdown dict."""
    reg = payload.get("regulated") or {}
    lam = _num(reg.get("lambda"), 0.1)
    iva_rate = _num(reg.get("iva_rate"), 0.1)
    include_iva = bool(cfg.get("include_iva", True))
    include_accisa = bool(cfg.get("include_accisa", True))
    iva_mult = 1 + iva_rate if include_iva else 1.0

    fascia = current_fascia(payload, now)
    base, base_source = energy_base(cfg, payload, fascia, pun_entity_value, now)

    vendor_disp = _num(cfg.get("vendor_disp_eur_kwh"))
    cdisp = _num(reg.get("cdisp_per_kwh"))
    disp = vendor_disp if vendor_disp > 0 else cdisp
    rete = _num(reg.get("rete_per_kwh"))
    oneri = _num(reg.get("oneri_per_kwh"))
    regulated_var = rete + oneri
    accisa = _num(reg.get("accisa_per_kwh")) if include_accisa else 0.0

    result: dict[str, Any] = {
        "tariff_type": cfg.get("tariff_type", TARIFF_FIXED_MONO),
        "fascia": fascia,
        "energy_source": base_source,
        "lambda": lam,
        "dispacciamento_eur_kwh": disp,
        "dispacciamento_fonte": "venditore" if vendor_disp > 0 else "ARERA",
        "rete_per_kwh": rete,
        "oneri_per_kwh": oneri,
        "regulated_var_eur_kwh": regulated_var,
        "accisa_eur_kwh": accisa,
        "iva_rate": iva_rate if include_iva else 0.0,
        "regulated_as_of": reg.get("as_of"),
    }

    if base is None:
        result.update({"real_kwh_cost": None, "energy_base_eur_kwh": None})
    else:
        energy_with_losses = base * (1 + lam)
        net = energy_with_losses + disp + regulated_var + accisa
        total = net * iva_mult
        result.update(
            {
                "energy_base_eur_kwh": round(base, 6),
                "energy_with_losses_eur_kwh": round(energy_with_losses, 6),
                "net_eur_kwh": round(net, 6),
                "iva_eur_kwh": round(total - net, 6),
                "real_kwh_cost": round(total, 6),
            }
        )

    potenza = _num(cfg.get("potenza_kw"), 3.0)
    quota_fissa = _num(cfg.get("fixed_fee_eur_year"))
    quota_potenza = _num(cfg.get("quota_potenza_eur_kw_year")) * potenza
    fixed_year_net = (
        quota_fissa
        + quota_potenza
        + _num(reg.get("rete_fixed_eur_year"))
        + _num(reg.get("rete_per_kw_year")) * potenza
        + _num(reg.get("oneri_fixed_eur_year"))
        + _num(reg.get("oneri_per_kw_year")) * potenza
        + (0.0 if vendor_disp > 0 else _num(reg.get("dispbt_eur_year")))
    )
    fixed_year = fixed_year_net * iva_mult
    result["fixed"] = {
        "eur_year": round(fixed_year, 4),
        "eur_month": round(fixed_year / 12, 4),
        "eur_day": round(fixed_year / 365, 5),
        "quota_fissa_venditore_eur_year": quota_fissa,
        "quota_potenza_venditore_eur_year": round(quota_potenza, 4),
        "potenza_kw": potenza,
        "iva_inclusa": include_iva,
    }
    return result


def pun_value_to_eur_kwh(state: Any, unit: str | None) -> float | None:
    """Normalize an external PUN sensor state to EUR/kWh (handles EUR/MWh and cEUR/kWh)."""
    val = _opt_num(state)
    if val is None:
        return None
    u = (unit or "").strip().lower().replace("\u20ac", "eur").replace(" ", "")
    if "mwh" in u:
        return val / 1000.0
    if u.startswith("c") or "cent" in u:
        return val / 100.0
    return val


def _band(prezzi: dict[str, Any], band: str, key: str) -> float | None:
    b = prezzi.get(band)
    if isinstance(b, dict):
        return _opt_num(b.get(key))
    return None


def prefill_from_offer(offer: dict[str, Any] | None) -> dict[str, Any]:
    """Map the API offer prefill block to config values. Empty dict if no offer."""
    if not offer:
        return {}
    tipo = offer.get("tipo")
    piano = offer.get("piano")
    prezzi = offer.get("prezzi_eur_kwh") or {}
    out: dict[str, Any] = {}
    key = "spread" if tipo == "variabile" else "fisso"

    def first(*bands: str) -> float | None:
        for b in bands:
            v = _band(prezzi, b, key)
            if v is not None:
                return v
        return None

    if tipo == "variabile":
        out["tariff_type"] = TARIFF_VARIABLE_ZONE
        if piano == "fasce":
            for band, field in (("f1", "price_f1"), ("f2", "price_f2"), ("f3", "price_f3")):
                v = _band(prezzi, band, "spread")
                if v is not None:
                    out[field] = v
        sp = first("f0", "f1", "f23", "f2", "f3")
        if sp is not None:
            out["spread"] = sp
        coeff = _opt_num(offer.get("pun_coefficiente"))
        if coeff:
            out["pun_coefficiente"] = coeff
    else:
        if piano in ("fasce", "bioraria"):
            out["tariff_type"] = TARIFF_FIXED_FASCE
            f1 = first("f1", "f0")
            if piano == "bioraria":
                f2 = f3 = first("f23", "f0", "f1")
            else:
                f2 = first("f2", "f23", "f0", "f1")
                f3 = first("f3", "f23", "f0", "f1")
            if f1 is not None:
                out["price_f1"] = f1
            if f2 is not None:
                out["price_f2"] = f2
            if f3 is not None:
                out["price_f3"] = f3
            mono = first("f0", "f1")
            if mono is not None:
                out["price_mono"] = mono
        else:
            out["tariff_type"] = TARIFF_FIXED_MONO
            mono = first("f0", "f1", "f23")
            if mono is not None:
                out["price_mono"] = mono

    qf = _opt_num(offer.get("quota_fissa_eur_year"))
    if qf is not None:
        out["fixed_fee_eur_year"] = qf
    qp = _opt_num(offer.get("quota_potenza_eur_kw_year"))
    if qp:
        out["quota_potenza_eur_kw_year"] = qp
    vd = _opt_num(offer.get("dispacciamento_eur_kwh"))
    if vd and vd > 0:
        out["vendor_disp_eur_kwh"] = vd
    return out

