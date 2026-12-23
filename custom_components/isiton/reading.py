"""Turn the chosen Home Assistant states into one IsItOn reading. No Home Assistant imports: unit-testable."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

ON_VOLTS = 180.0    # any phase at or above this: grid present
OFF_VOLTS = 100.0   # every phase below this: grid absent
UNITS_V = {"V": 1.0, "kV": 1000.0, "mV": 0.001}
UNITS_HZ = {"Hz": 1.0, "kHz": 1000.0, "mHz": 0.001}
BAD = ("unknown", "unavailable", "none", "")


@dataclass
class Sample:
    """One entity's value as Home Assistant last reported it."""
    state: str | None
    unit: str | None
    reported: datetime | None


def _num(s: Sample | None, units: dict[str, float], now: datetime, stale: timedelta) -> float | None:
    if s is None or s.state is None or str(s.state).lower() in BAD:
        return None
    if s.reported is None or now - s.reported > stale:
        return None
    try:
        v = float(s.state)
    except (TypeError, ValueError):
        return None
    return v * units.get(s.unit or next(iter(units)), 1.0)


def grid_from(volts: list[float | None], grid_bin: str | None) -> str:
    """Voltage decides first (it measures the grid itself); an on/off grid sensor is the fallback.
    Zero import, a battery running the house or a missing reading never count as 'off'."""
    known = [v for v in volts if v is not None]
    if known:
        if max(known) >= ON_VOLTS:
            return "on"
        if len(known) == len([v for v in volts]) and max(known) < OFF_VOLTS:
            return "off"
        return "unknown"
    if grid_bin in ("on", "off"):
        return grid_bin
    return "unknown"


def build(samples: dict[str, Sample | None], now: datetime, stale: timedelta) -> dict | None:
    """samples keys: v1, v2, v3, hz (sensors) and grid (binary sensor). Returns the body for /ingest/ha,
    or None when none of the chosen sensors has reported recently (nothing is guessed)."""
    vkeys = [k for k in ("v1", "v2", "v3") if k in samples]
    volts = [_num(samples[k], UNITS_V, now, stale) for k in vkeys]
    hz = _num(samples.get("hz"), UNITS_HZ, now, stale) if "hz" in samples else None
    gs = samples.get("grid")
    grid_bin = None
    if gs is not None and gs.reported is not None and now - gs.reported <= stale and gs.state in ("on", "off"):
        grid_bin = gs.state
    fresh = [samples[k] for k in samples if samples[k] is not None and samples[k].reported is not None
             and now - samples[k].reported <= stale and str(samples[k].state).lower() not in BAD]
    if not fresh:
        return None
    observed = min(max(s.reported for s in fresh), now)
    body: dict = {"observed_at": observed.isoformat(timespec="seconds"), "grid": grid_from(volts, grid_bin)}
    for k, v in zip(vkeys, volts):
        if v is not None and 0 <= v <= 400:
            body[k] = round(v, 1)
    if hz is not None and 0 <= hz <= 70:
        body["hz"] = round(hz, 2)
    return body
