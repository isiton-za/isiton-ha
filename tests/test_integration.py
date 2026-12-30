"""Set-up screens and the running connection, inside a test Home Assistant. isiton.co.za is replaced by a fake."""
from datetime import timedelta
import json
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMockResponse

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.util import dt as dt_util

from custom_components.isiton.const import API_URL, DOMAIN, INGEST_URL

V = {"unit_of_measurement": "V", "device_class": "voltage"}
HZ = {"unit_of_measurement": "Hz", "device_class": "frequency"}
TOKEN = "T" * 43


class FakeIsItOn:
    """Answers like isiton.co.za: /api actions and /ingest/ha. Records everything it receives."""

    def __init__(self) -> None:
        self.state = "waiting_for_email"
        self.calls: list[dict] = []
        self.readings: list[dict] = []
        self.ingest_status = 200
        self.offline = False

    async def api(self, method, url, data):
        self.calls.append(data)
        a = data["action"]
        if a == "ha.pair_start":
            return AiohttpClientMockResponse(method, url, json={"ok": True, "state": "waiting_for_email"})
        if a == "ha.pair_status":
            extra = {"code": "ABC123", "area": "Waterkloof Ridge", "area_id": "waterkloof-ridge", "block": "WR-12"} if self.state not in ("waiting_for_email", "waiting_for_street") else {}
            return AiohttpClientMockResponse(method, url, json={"ok": True, "state": self.state, **extra})
        if a == "ha.stop":
            self.state = "stopped"
            return AiohttpClientMockResponse(method, url, json={"ok": True})
        if a == "pub.area":
            return AiohttpClientMockResponse(method, url, json={"ok": True, "data": {"id": "waterkloof-ridge", "name": "Waterkloof Ridge", "status": {"state": "unknown", "label": "Not enough homes"}}})
        return AiohttpClientMockResponse(method, url, json={"ok": False, "error": "Unknown action"})

    async def ingest(self, method, url, data):
        if self.offline:
            import aiohttp
            raise aiohttp.ClientConnectionError("offline")
        self.readings.append(data)
        return AiohttpClientMockResponse(method, url, status=self.ingest_status, json={"ok": self.ingest_status == 200})


@pytest.fixture
def fake(aioclient_mock):
    f = FakeIsItOn()
    aioclient_mock.post(API_URL, side_effect=f.api)
    aioclient_mock.post(INGEST_URL, side_effect=f.ingest)
    return f


def set_grid(hass, l1="245.3", l2="244.6", l3="249.0", hz="50.04"):
    hass.states.async_set("sensor.meter_l1", l1, V, force_update=True)
    hass.states.async_set("sensor.meter_l2", l2, V, force_update=True)
    hass.states.async_set("sensor.meter_l3", l3, V, force_update=True)
    hass.states.async_set("sensor.inverter_hz", hz, HZ, force_update=True)


async def test_flow_checks_sensors_then_emails(hass: HomeAssistant, fake) -> None:
    set_grid(hass)
    hass.states.async_set("sensor.broken", "unavailable", V)
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert r["type"] is FlowResultType.FORM and r["step_id"] == "user"

    r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
    assert r["errors"] == {"base": "need_grid"}
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"grid_voltage_l1": "sensor.broken"})
    assert r["errors"] == {"grid_voltage_l1": "unavailable"}

    r = await hass.config_entries.flow.async_configure(r["flow_id"], {
        "grid_voltage_l1": "sensor.meter_l1", "grid_voltage_l2": "sensor.meter_l2", "grid_voltage_l3": "sensor.meter_l3",
        "grid_frequency": "sensor.inverter_hz"})
    assert r["step_id"] == "email" and "245 V" in r["description_placeholders"]["values"]

    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"email": " Owner@Example.test "})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    start = [c for c in fake.calls if c["action"] == "ha.pair_start"][0]["args"]
    assert start["email"] == "owner@example.test" and start["phases"] == "3"
    assert start["meta"]["fields"] == ["hz", "v1", "v2", "v3"]
    assert len(start["token"]) >= 32 and start["token"] == r["data"]["token"]
    assert "sensor.meter_l1" not in json.dumps(start)            # entity names never leave the house
    await hass.async_block_till_done()


async def setup_entry(hass, fake, state="sharing"):
    fake.state = state
    set_grid(hass)
    entry = MockConfigEntry(domain=DOMAIN, data={"token": TOKEN, "email": "owner@example.test",
        "grid_voltage_l1": "sensor.meter_l1", "grid_voltage_l2": "sensor.meter_l2", "grid_voltage_l3": "sensor.meter_l3",
        "grid_frequency": "sensor.inverter_hz"})
    entry.add_to_hass(hass)
    with patch("custom_components.isiton.random.uniform", return_value=5):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry


async def tick(hass, seconds):
    await hass.async_block_till_done()   # newer Home Assistant delivers state changes on the next loop turn: let them land first
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
    await hass.async_block_till_done()


async def test_nothing_sent_before_confirmation(hass: HomeAssistant, fake) -> None:
    await setup_entry(hass, fake, state="waiting_for_email")
    assert hass.states.get("sensor.isiton_connection").state == "waiting_for_email"
    await tick(hass, 10)
    set_grid(hass, l1="0", l2="0", l3="0")
    await hass.async_block_till_done()
    assert fake.readings == []


async def test_sharing_sends_readings_and_changes(hass: HomeAssistant, fake) -> None:
    await setup_entry(hass, fake)
    assert hass.states.get("sensor.isiton_connection").state == "sharing"
    await tick(hass, 10)
    assert fake.readings and fake.readings[-1]["grid"] == "on" and fake.readings[-1]["v3"] == 249.0
    assert set(fake.readings[-1]) == {"observed_at", "grid", "v1", "v2", "v3", "hz"}
    n = len(fake.readings)
    set_grid(hass, l1="0", l2="0", l3="0", hz="0")        # outage: sent within seconds, not at the next 5 minutes
    await tick(hass, 6)
    assert len(fake.readings) == n + 1 and fake.readings[-1]["grid"] == "off"
    assert hass.states.get("sensor.isiton_grid_as_shared").state == "off"


async def test_offline_readings_kept_then_sent(hass: HomeAssistant, fake) -> None:
    await setup_entry(hass, fake)
    fake.offline = True
    await tick(hass, 10)
    set_grid(hass, l1="0", l2="0", l3="0")
    await tick(hass, 6)
    hub = hass.config_entries.async_entries(DOMAIN)[0].runtime_data
    assert len(hub.queue) >= 2 and fake.readings == []
    fake.offline = False
    await tick(hass, 10 + 300)
    assert [r["grid"] for r in fake.readings][:2] == ["on", "off"] and len(hub.queue) == 0


async def test_paused_at_isiton_stops_sending(hass: HomeAssistant, fake) -> None:
    await setup_entry(hass, fake)
    fake.ingest_status = 403
    fake.state = "paused"
    await tick(hass, 10)
    assert hass.states.get("sensor.isiton_connection").state == "paused"
    n = len(fake.readings)
    await tick(hass, 10 + 300)
    assert len(fake.readings) == n


async def test_stale_sensor_sends_nothing(hass: HomeAssistant, fake) -> None:
    await setup_entry(hass, fake)
    hass.states.async_set("sensor.meter_l1", "unavailable", V)
    hass.states.async_set("sensor.meter_l2", "unavailable", V)
    hass.states.async_set("sensor.meter_l3", "unavailable", V)
    hass.states.async_set("sensor.inverter_hz", "unavailable", HZ)
    await tick(hass, 10)
    assert fake.readings == [] or all(r["grid"] != "off" for r in fake.readings)


async def test_remove_stops_sharing(hass: HomeAssistant, fake) -> None:
    entry = await setup_entry(hass, fake)
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert any(c["action"] == "ha.stop" and c["args"]["token"] == TOKEN for c in fake.calls)


async def test_diagnostics_hide_token_email_and_location(hass: HomeAssistant, fake) -> None:
    from custom_components.isiton.diagnostics import async_get_config_entry_diagnostics
    entry = await setup_entry(hass, fake)
    assert entry.runtime_data.info.get("area") == "Waterkloof Ridge"   # the hub does know the location
    d = json.dumps(await async_get_config_entry_diagnostics(hass, entry))
    assert TOKEN not in d and "owner@example.test" not in d
    for secret in ("ABC123", "Waterkloof Ridge", "waterkloof-ridge", "WR-12"):
        assert secret not in d
