"""IsItOn sensors: the connection, what was last shared, and the public status of your suburb."""
from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import IsItOnConfigEntry, IsItOnHub, signal
from .const import BASE_URL, DOMAIN, MANAGE_URL, STATES

AREA_STATES = ["on", "outage", "partial", "returning", "low", "municipal", "not_enough_homes"]


class _Base(SensorEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, hub: IsItOnHub, key: str) -> None:
        self.hub = hub
        self._attr_unique_id = f"{hub.entry.entry_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, hub.entry.entry_id)}, name="IsItOn?", manufacturer="IsItOn?",
                                            entry_type=DeviceEntryType.SERVICE, configuration_url=MANAGE_URL)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(async_dispatcher_connect(self.hass, signal(self.hub.entry.entry_id), self._update))

    @callback
    def _update(self) -> None:
        self.async_write_ha_state()


class ConnectionSensor(_Base):
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = STATES
    _attr_icon = "mdi:transmission-tower-export"

    def __init__(self, hub: IsItOnHub) -> None:
        super().__init__(hub, "connection")

    @property
    def native_value(self) -> str:
        return self.hub.state if self.hub.state in STATES else "unknown"

    @property
    def extra_state_attributes(self) -> dict:
        i = self.hub.info
        return {"suburb": i.get("area"), "street_block": i.get("block"), "connection_code": i.get("code"),
                "readings_waiting": len(self.hub.queue), "last_error": self.hub.last_error, "manage": MANAGE_URL}


class SharedGridSensor(_Base):
    """The grid value IsItOn last received from this home (on/off/unknown)."""
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["on", "off", "unknown"]
    _attr_icon = "mdi:transmission-tower"

    def __init__(self, hub: IsItOnHub) -> None:
        super().__init__(hub, "shared_grid")

    @property
    def native_value(self) -> str | None:
        return self.hub.grid


class LastSentSensor(_Base):
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, hub: IsItOnHub) -> None:
        super().__init__(hub, "last_shared")

    @property
    def native_value(self):
        return self.hub.last_sent


class AreaSensor(_Base):
    """The public IsItOn status of the suburb, from many homes together (needs enough homes for a public status)."""
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = AREA_STATES
    _attr_icon = "mdi:home-lightning-bolt"

    def __init__(self, hub: IsItOnHub) -> None:
        super().__init__(hub, "area_power")

    @property
    def native_value(self) -> str | None:
        st = (self.hub.area.get("status") or {}).get("state")
        if not self.hub.area:
            return None
        return st if st in AREA_STATES else "not_enough_homes"

    @property
    def extra_state_attributes(self) -> dict:
        a = self.hub.area
        s = a.get("status") or {}
        return {"suburb": a.get("name"), "label": s.get("label"), "since": s.get("since"), "coverage": a.get("coverage"),
                "page": f"{BASE_URL}/#{a.get('id')}" if a.get("id") else BASE_URL}


async def async_setup_entry(hass: HomeAssistant, entry: IsItOnConfigEntry, add: AddEntitiesCallback) -> None:
    hub = entry.runtime_data
    add([ConnectionSensor(hub), SharedGridSensor(hub), LastSentSensor(hub), AreaSensor(hub)])
