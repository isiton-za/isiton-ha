"""Talking to isiton.co.za. Outbound HTTPS only; nothing ever calls into Home Assistant."""
from __future__ import annotations

import asyncio
from typing import Any

import aiohttp

from .const import API_URL, INGEST_URL, VERSION

HEADERS = {"Content-Type": "application/json", "X-IsItOn": "1", "User-Agent": f"IsItOn-HomeAssistant/{VERSION}"}
TIMEOUT = aiohttp.ClientTimeout(total=20)


class IsItOnError(Exception):
    """IsItOn could not be reached or answered with an error."""


class IsItOnApi:
    def __init__(self, session: aiohttp.ClientSession, token: str) -> None:
        self._s = session
        self.token = token

    async def _call(self, action: str, args: dict[str, Any]) -> dict[str, Any]:
        try:
            async with self._s.post(API_URL, json={"action": action, "args": args}, headers=HEADERS, timeout=TIMEOUT) as r:
                if r.status >= 500:
                    raise IsItOnError(f"IsItOn answered {r.status}")
                data = await r.json(content_type=None)
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as e:
            raise IsItOnError(f"Could not reach IsItOn: {type(e).__name__}") from e
        if not isinstance(data, dict):
            raise IsItOnError("Unexpected answer from IsItOn")
        return data

    async def pair_start(self, email: str, phases: int, fields: list[str], ha_version: str) -> dict[str, Any]:
        return await self._call("ha.pair_start", {"token": self.token, "email": email, "phases": str(phases),
                                                  "meta": {"integration": VERSION, "ha_version": ha_version, "fields": fields}})

    async def status(self) -> dict[str, Any]:
        return await self._call("ha.pair_status", {"token": self.token})

    async def stop(self) -> dict[str, Any]:
        return await self._call("ha.stop", {"token": self.token})

    async def area(self, area_id: str) -> dict[str, Any]:
        r = await self._call("pub.area", {"id": area_id})
        return r.get("data") or {}

    async def push(self, body: dict[str, Any]) -> int:
        """Send one reading. Returns the HTTP status (0 when IsItOn could not be reached)."""
        try:
            async with self._s.post(INGEST_URL, json=body, timeout=TIMEOUT,
                                    headers={**HEADERS, "Authorization": f"Bearer {self.token}"}) as r:
                return r.status
        except (aiohttp.ClientError, asyncio.TimeoutError):
            return 0
