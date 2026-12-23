"""Set-up screens: pick the grid sensors, check they look like mains, then ask IsItOn to email a confirmation link."""
from __future__ import annotations

import hashlib
import secrets
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import __version__ as HA_VERSION
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import IsItOnApi, IsItOnError
from .const import CONF_EMAIL, CONF_GRID, CONF_HZ, CONF_TOKEN, CONF_V1, CONF_V2, CONF_V3, DOMAIN, SENSOR_KEYS
from .reading import UNITS_HZ, UNITS_V

EMAIL_RE = r"^[^\s@]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,}$"


def _sensor_schema(d: dict[str, Any]) -> dict:
    volt = selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor", device_class="voltage"))
    return {
        vol.Optional(CONF_V1, description={"suggested_value": d.get(CONF_V1)}): volt,
        vol.Optional(CONF_V2, description={"suggested_value": d.get(CONF_V2)}): volt,
        vol.Optional(CONF_V3, description={"suggested_value": d.get(CONF_V3)}): volt,
        vol.Optional(CONF_HZ, description={"suggested_value": d.get(CONF_HZ)}):
            selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor", device_class="frequency")),
        vol.Optional(CONF_GRID, description={"suggested_value": d.get(CONF_GRID)}):
            selector.EntitySelector(selector.EntitySelectorConfig(domain="binary_sensor")),
    }


def check_sensors(hass: HomeAssistant, d: dict[str, Any]) -> tuple[dict[str, str], str]:
    """Errors per field, plus a short summary of the current values for the confirmation text."""
    errors: dict[str, str] = {}
    chosen = {k: d[k] for k in SENSOR_KEYS if d.get(k)}
    if not (chosen.get(CONF_V1) or chosen.get(CONF_GRID)):
        errors["base"] = "need_grid"
        return errors, ""
    if (chosen.get(CONF_V2) or chosen.get(CONF_V3)) and not chosen.get(CONF_V1):
        errors[CONF_V1] = "need_l1"
    if len(set(chosen.values())) != len(chosen):
        errors["base"] = "duplicate"
    shown = []
    for k, eid in chosen.items():
        st = hass.states.get(eid)
        if st is None or st.state in ("unknown", "unavailable"):
            errors[k] = "unavailable"
            continue
        if k == CONF_GRID:
            if st.state not in ("on", "off"):
                errors[k] = "not_on_off"
            shown.append(f"grid {st.state}")
            continue
        units = UNITS_HZ if k == CONF_HZ else UNITS_V
        try:
            v = float(st.state) * units.get(st.attributes.get("unit_of_measurement") or next(iter(units)), 1.0)
        except ValueError:
            errors[k] = "not_number"
            continue
        if k == CONF_HZ:
            if not 40 <= v <= 70 and v != 0:
                errors[k] = "not_frequency"
            shown.append(f"{v:.2f} Hz")
        else:
            if v > 400:
                errors[k] = "not_voltage"
            shown.append(f"{v:.0f} V")
    return errors, ", ".join(shown)


class IsItOnConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors, summary = check_sensors(self.hass, user_input)
            if not errors:
                self._data = dict(user_input)
                self._data["_summary"] = summary
                return await self.async_step_email()
        return self.async_show_form(step_id="user", data_schema=vol.Schema(_sensor_schema(user_input or {})), errors=errors)

    async def async_step_email(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders = {"values": self._data.get("_summary", ""), "error": ""}
        if user_input is not None:
            email = user_input[CONF_EMAIL].strip().lower()
            sensors = {k: self._data[k] for k in SENSOR_KEYS if self._data.get(k)}
            await self.async_set_unique_id(hashlib.sha256((email + "|" + "|".join(sorted(sensors.values()))).encode()).hexdigest()[:32])
            self._abort_if_unique_id_configured()
            token = secrets.token_urlsafe(32)
            fields = sorted(f for f, k in (("v1", CONF_V1), ("v2", CONF_V2), ("v3", CONF_V3), ("hz", CONF_HZ), ("grid", CONF_GRID))
                            if sensors.get(k))
            phases = 3 if (sensors.get(CONF_V2) or sensors.get(CONF_V3)) else 1
            try:
                r = await IsItOnApi(async_get_clientsession(self.hass), token).pair_start(email, phases, fields, HA_VERSION)
            except IsItOnError:
                errors["base"] = "cannot_connect"
            else:
                if r.get("ok"):
                    return self.async_create_entry(title=f"IsItOn? ({email})", data={CONF_TOKEN: token, CONF_EMAIL: email, **sensors})
                errors["base"] = "refused"
                placeholders["error"] = str(r.get("error", ""))[:200]
        return self.async_show_form(
            step_id="email",
            data_schema=vol.Schema({vol.Required(CONF_EMAIL): selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.EMAIL, autocomplete="email"))}),
            errors=errors, description_placeholders=placeholders)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return IsItOnOptionsFlow()


class IsItOnOptionsFlow(OptionsFlow):
    """Change which grid sensors are read. The connection itself stays the same."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        current = {**self.config_entry.data, **self.config_entry.options}
        if user_input is not None:
            errors, _ = check_sensors(self.hass, user_input)
            if not errors:
                return self.async_create_entry(data={k: user_input.get(k) for k in SENSOR_KEYS})
        return self.async_show_form(step_id="init", data_schema=vol.Schema(_sensor_schema(user_input or current)), errors=errors)
