"""Diagnostics download: never includes the token, the email address or where the home is (suburb, street block)."""
from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from . import IsItOnConfigEntry
from .const import CONF_EMAIL, CONF_TOKEN

REDACT = {CONF_TOKEN, CONF_EMAIL, "title"}
INFO_REDACT = {"code", "area", "area_id", "block"}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: IsItOnConfigEntry) -> dict[str, Any]:
    hub = entry.runtime_data
    return {
        "entry": async_redact_data({**entry.data, **entry.options}, REDACT),
        "state": hub.state,
        "info": async_redact_data(hub.info, INFO_REDACT),
        "shared_grid": hub.grid,
        "last_sent": hub.last_sent.isoformat() if hub.last_sent else None,
        "readings_waiting": len(hub.queue),
        "last_error": hub.last_error,
    }
