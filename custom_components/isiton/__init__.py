"""IsItOn? for Home Assistant: share your grid status, voltage and frequency to show whether your street has power.

Read-only and outbound-only: the integration reads the grid sensors the owner picked and posts them to isiton.co.za.
Nothing is sent until the owner confirms the email link and their street. Removing the integration stops sharing.
"""
from __future__ import annotations

import asyncio
from collections import deque
from datetime import datetime, timedelta
import logging
import random
from typing import Any, Callable

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform, __version__ as HA_VERSION
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_call_later, async_track_state_change_event, async_track_time_interval
from homeassistant.util import dt as dt_util

from .api import IsItOnApi, IsItOnError
from .const import (AREA_INTERVAL, BUFFER_MAX, CHANGE_MIN_GAP, CONF_EMAIL, CONF_GRID, CONF_HZ, CONF_TOKEN, CONF_V1,
                    CONF_V2, CONF_V3, DOMAIN, PUSH_INTERVAL, SEND_BATCH, STALE_AFTER, STATUS_SHARING, STATUS_WAITING,
                    WAITING)
SETTLE = timedelta(seconds=5)
from .reading import Sample, build

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.SENSOR, Platform.BUTTON]
FIELD_OF = {CONF_V1: "v1", CONF_V2: "v2", CONF_V3: "v3", CONF_HZ: "hz", CONF_GRID: "grid"}

type IsItOnConfigEntry = ConfigEntry["IsItOnHub"]


def signal(entry_id: str) -> str:
    return f"{DOMAIN}_{entry_id}_update"


class IsItOnHub:
    """Keeps the connection state, sends readings and remembers the ones IsItOn hasn't received yet."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.api = IsItOnApi(async_get_clientsession(hass), entry.data[CONF_TOKEN])
        self.state: str = "unknown"
        self.info: dict[str, Any] = {}
        self.area: dict[str, Any] = {}
        self.grid: str | None = None            # last grid value shared
        self.last_sent: datetime | None = None
        self.last_error: str | None = None
        self.queue: deque[dict] = deque(maxlen=BUFFER_MAX)
        self._last_change_push: datetime | None = None
        self._last_queued_grid: str | None = None
        self._debounce: Callable[[], None] | None = None
        self._unsubs: list[Callable[[], None]] = []
        self._status_due: datetime = dt_util.utcnow()
        self._area_due: datetime = dt_util.utcnow()
        self._lock = asyncio.Lock()

    # ---------- which entities ----------
    @property
    def entities(self) -> dict[str, str]:
        opts = {**self.entry.data, **self.entry.options}
        return {FIELD_OF[k]: opts[k] for k in FIELD_OF if opts.get(k)}

    def _samples(self) -> dict[str, Sample | None]:
        out: dict[str, Sample | None] = {}
        for field, eid in self.entities.items():
            st = self.hass.states.get(eid)
            out[field] = None if st is None else Sample(
                st.state, st.attributes.get("unit_of_measurement"), getattr(st, "last_reported", None) or st.last_updated)
        return out

    # ---------- life cycle ----------
    async def async_start(self) -> None:
        await self.async_refresh_status()
        # spread homes over the five minutes instead of all sending on the clock
        first = random.uniform(5, PUSH_INTERVAL.total_seconds())
        self._unsubs.append(async_call_later(self.hass, first, self._tick_first))
        self._unsubs.append(async_track_state_change_event(self.hass, list(self.entities.values()), self._on_change))
        self._unsubs.append(async_track_time_interval(self.hass, self._status_tick, STATUS_WAITING))

    @callback
    def _tick_first(self, _now: datetime) -> None:
        self.hass.async_create_task(self._tick(_now))
        self._unsubs.append(async_track_time_interval(self.hass, self._tick, PUSH_INTERVAL))

    def stop(self) -> None:
        if self._debounce:
            self._debounce()
            self._debounce = None
        while self._unsubs:
            self._unsubs.pop()()

    def _notify(self) -> None:
        async_dispatcher_send(self.hass, signal(self.entry.entry_id))

    # ---------- status ----------
    async def async_refresh_status(self) -> None:
        try:
            r = await self.api.status()
            if r.get("ok"):
                self.state = r.get("state", "unknown")
                self.info = {k: r.get(k) for k in ("code", "area", "area_id", "block", "last_reading")}
                self.last_error = None if self.state != "unknown" else self.last_error
            else:
                self.last_error = str(r.get("error", "IsItOn refused the status check"))[:200]
        except IsItOnError as e:
            self.last_error = str(e)
        now = dt_util.utcnow()
        self._status_due = now + (STATUS_WAITING if self.state in WAITING else STATUS_SHARING)
        if self.state == "sharing" and self.info.get("area_id") and now >= self._area_due:
            try:
                self.area = await self.api.area(self.info["area_id"])
            except IsItOnError:
                pass
            self._area_due = now + AREA_INTERVAL
        self._notify()

    async def _status_tick(self, now: datetime) -> None:
        if now >= self._status_due or (self.state == "sharing" and now >= self._area_due):
            await self.async_refresh_status()

    # ---------- readings ----------
    @callback
    def _on_change(self, event: Event) -> None:
        """A grid sensor changed. Wait a few seconds so all phases settle, then send at once if the grid went
        between on, off and unknown (an outage or a restoration). At most one such reading every 30 seconds."""
        if self.state != "sharing" or self._debounce is not None:
            return
        wait = SETTLE.total_seconds()
        if self._last_change_push:
            wait = max(wait, (self._last_change_push + CHANGE_MIN_GAP - dt_util.utcnow()).total_seconds())
        self._debounce = async_call_later(self.hass, wait, self._changed)

    @callback
    def _changed(self, _now: datetime) -> None:
        self._debounce = None
        if self.state != "sharing":
            return
        body = build(self._samples(), dt_util.utcnow(), STALE_AFTER)
        if body is None or body["grid"] == (self._last_queued_grid or self.grid):
            return
        self._last_change_push = dt_util.utcnow()
        self.hass.async_create_task(self._send(body))

    async def _tick(self, now: datetime) -> None:
        if self.state in WAITING or self.state in ("unknown", "error", "expired"):
            await self.async_refresh_status()
        if self.state != "sharing":
            return
        body = build(self._samples(), dt_util.utcnow(), STALE_AFTER)
        if body is None:
            self.last_error = "The chosen grid sensors haven't reported for 15 minutes; nothing was sent."
            self._notify()
            await self._flush()
            return
        await self._send(body)

    async def _send(self, body: dict) -> None:
        self._last_queued_grid = body["grid"]
        if not self.queue or self.queue[-1].get("observed_at") != body.get("observed_at") or self.queue[-1].get("grid") != body.get("grid"):
            self.queue.append(body)
        await self._flush()

    async def _flush(self) -> None:
        async with self._lock:
            sent = 0
            while self.queue and sent < SEND_BATCH:
                body = self.queue[0]
                code = await self.api.push(body)
                if code == 200:
                    self.queue.popleft()
                    sent += 1
                    self.grid = body["grid"]
                    self.last_sent = dt_util.parse_datetime(body["observed_at"])
                    self.last_error = None
                elif code == 422:                # IsItOn refused this reading (too old, bad value): drop it
                    self.queue.popleft()
                    self.last_error = "IsItOn refused a reading as invalid"
                elif code in (401, 403):         # not confirmed, paused or stopped: ask what changed
                    self.queue.clear()
                    await self.async_refresh_status()
                    break
                else:                            # offline, 429 or server trouble: keep it for the next cycle
                    self.last_error = "IsItOn could not be reached; readings are kept and sent later" if code == 0 else f"IsItOn answered {code}; will retry"
                    break
            self._notify()


async def async_setup_entry(hass: HomeAssistant, entry: IsItOnConfigEntry) -> bool:
    hub = IsItOnHub(hass, entry)
    entry.runtime_data = hub
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await hub.async_start()
    entry.async_on_unload(entry.add_update_listener(_reload))
    return True


async def _reload(hass: HomeAssistant, entry: IsItOnConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: IsItOnConfigEntry) -> bool:
    entry.runtime_data.stop()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Removing the integration stops sharing at IsItOn straight away."""
    try:
        await IsItOnApi(async_get_clientsession(hass), entry.data[CONF_TOKEN]).stop()
    except IsItOnError as e:
        _LOGGER.warning("Could not tell IsItOn to stop sharing (%s). Stop it at https://isiton.co.za/me", e)


async def async_resend(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, Any]:
    hub: IsItOnHub = entry.runtime_data
    fields = sorted(hub.entities)
    phases = 3 if ("v2" in fields or "v3" in fields) else 1
    r = await hub.api.pair_start(entry.data[CONF_EMAIL], phases, fields, HA_VERSION)
    await hub.async_refresh_status()
    return r
