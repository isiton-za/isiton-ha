"""Button: send the confirmation email again (for when it got lost or expired)."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import IsItOnConfigEntry, async_resend
from .api import IsItOnError
from .const import DOMAIN, MANAGE_URL, WAITING


class ResendButton(ButtonEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "resend"
    _attr_icon = "mdi:email-sync"

    def __init__(self, entry: IsItOnConfigEntry) -> None:
        self.entry = entry
        self._attr_unique_id = f"{entry.entry_id}_resend"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.entry_id)}, name="IsItOn?", manufacturer="IsItOn?",
                                            entry_type=DeviceEntryType.SERVICE, configuration_url=MANAGE_URL)

    async def async_press(self) -> None:
        if self.entry.runtime_data.state not in (*WAITING, "expired", "unknown"):
            raise HomeAssistantError("This connection is already confirmed. Manage it at https://isiton.co.za/me")
        try:
            r = await async_resend(self.hass, self.entry)
        except IsItOnError as e:
            raise HomeAssistantError(str(e)) from e
        if not r.get("ok"):
            raise HomeAssistantError(str(r.get("error", "IsItOn refused the request")))


async def async_setup_entry(hass: HomeAssistant, entry: IsItOnConfigEntry, add: AddEntitiesCallback) -> None:
    add([ResendButton(entry)])
