"""The reading rules: voltage decides, stale or missing values are never guessed."""
from datetime import datetime, timedelta, timezone

from custom_components.isiton.reading import Sample, build, grid_from

NOW = datetime(2026, 12, 15, 8, 0, tzinfo=timezone.utc)
STALE = timedelta(minutes=15)


def s(v, unit="V", age=1):
    return Sample(v, unit, NOW - timedelta(minutes=age))


def test_grid_rules():
    assert grid_from([231.0], None) == "on"
    assert grid_from([0.0], None) == "off"
    assert grid_from([150.0], None) == "unknown"            # brown-out: not called either way
    assert grid_from([0.0, 0.0, 236.0], None) == "on"       # one phase present: partial is judged by IsItOn per phase
    assert grid_from([0.0, None, 0.0], None) == "unknown"   # a phase missing: never call it off
    assert grid_from([], "off") == "off"
    assert grid_from([None], "on") == "on"
    assert grid_from([], None) == "unknown"


def test_build_three_phase_with_frequency():
    b = build({"v1": s("245.36"), "v2": s("244.6"), "v3": s("249.0"), "hz": s("50.04", "Hz")}, NOW, STALE)
    assert b == {"observed_at": (NOW - timedelta(minutes=1)).isoformat(timespec="seconds"), "grid": "on",
                 "v1": 245.4, "v2": 244.6, "v3": 249.0, "hz": 50.04}


def test_units_converted():
    b = build({"v1": s("0.231", "kV")}, NOW, STALE)
    assert b["v1"] == 231.0 and b["grid"] == "on"


def test_stale_sensor_sends_nothing():
    assert build({"v1": s("231", age=30)}, NOW, STALE) is None
    assert build({"v1": s("unavailable")}, NOW, STALE) is None


def test_stale_phase_not_guessed():
    b = build({"v1": s("0"), "v2": s("0", age=40)}, NOW, STALE)
    assert b["grid"] == "unknown" and "v2" not in b


def test_binary_fallback_and_nothing_extra():
    b = build({"grid": Sample("off", None, NOW)}, NOW, STALE)
    assert b == {"observed_at": NOW.isoformat(timespec="seconds"), "grid": "off"}
    assert set(build({"v1": s("231")}, NOW, STALE)) <= {"observed_at", "grid", "v1", "v2", "v3", "hz"}
