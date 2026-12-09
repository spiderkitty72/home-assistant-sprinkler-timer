"""Tests for depth goals and rainfall."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.sprinkler_timer.const import DOMAIN

from .conftest import ZONES

LAWN = {
    "id": "z4",
    "name": "Lawn",
    "entity_id": "switch.lawn",
    "manual_minutes": 10,
    "max_run_minutes": 30,
    "hard_limit_minutes": 120,
    "enabled": True,
    "depth_goal": True,
    "weekly_goal_in": 1.0,
    "delivery_rate": 1.5,
    "rate_unit": "in_hr",
    "goal_can_raise_max": False,
}

LAWN_PROGRAM = {
    "id": "pl",
    "name": "Lawn days",
    "days": ["mon", "wed", "fri"],
    "start_time": "06:00:00",
    "gap_seconds": 0,
    "sequence": [{"zone_id": "z4", "minutes": 0}, {"zone_id": "z1", "minutes": 10}],
}

WATER = "sensor.yard_lawn_water_this_week"
REMAINING = "sensor.yard_time_remaining"


def _local(*args) -> datetime:
    return datetime(*args, tzinfo=dt_util.get_default_time_zone())


def _state(hass: HomeAssistant, entity_id: str) -> str:
    return hass.states.get(entity_id).state


async def _setup(hass: HomeAssistant, lawn=None, **options) -> MockConfigEntry:
    # Show sensors in inches, as a US install would.
    hass.config.units = US_CUSTOMARY_SYSTEM
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Yard",
        options={
            "week_start": "sun",
            "zones": [*ZONES, {**LAWN, **(lawn or {})}],
            "programs": [LAWN_PROGRAM],
            **options,
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _go_to(hass, freezer: FrozenDateTimeFactory, when: datetime) -> None:
    freezer.move_to(when)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def _tick(hass, freezer: FrozenDateTimeFactory, **delta) -> None:
    freezer.tick(timedelta(**delta))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def test_weekly_goal_split_across_runs(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, outputs
) -> None:
    """1 in/week over Mon, Wed, Fri at 1.5 in/hr is 13.3 minutes a run."""
    freezer.move_to(_local(2026, 12, 7, 5, 0))  # Monday
    await _setup(hass)
    attrs = hass.states.get(WATER).attributes
    assert attrs["runs_left"] == 3
    assert attrs["minutes_per_run"] == pytest.approx(13.3, abs=0.05)
    assert float(_state(hass, WATER)) == 0

    # The multiplier does not change depth goal zones.
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.yard_lawn_days_multiplier", "value": 2},
        blocking=True,
    )

    await _go_to(hass, freezer, _local(2026, 12, 7, 6, 0, 0))
    assert _state(hass, "switch.lawn") == "on"
    assert float(_state(hass, REMAINING)) == pytest.approx(13.33, abs=0.02)

    await _tick(hass, freezer, minutes=13, seconds=21)
    assert _state(hass, "switch.lawn") == "off"
    # Front lawn is a basic zone, so the 2x multiplier applies: 20 minutes.
    assert _state(hass, "switch.front") == "on"
    assert float(_state(hass, REMAINING)) == pytest.approx(20, abs=0.02)

    assert float(_state(hass, WATER)) == pytest.approx(0.333, abs=0.002)
    attrs = hass.states.get(WATER).attributes
    assert attrs["runs_left"] == 2
    assert attrs["minutes_per_run"] == pytest.approx(13.3, abs=0.1)


async def test_weekly_rain_sensor_reduces_runs(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, outputs
) -> None:
    """0.4 in of rain leaves 0.6 in over 3 runs: 8 minutes each."""
    freezer.move_to(_local(2026, 12, 7, 5, 0))
    hass.states.async_set("sensor.rain_week", "0.4", {"unit_of_measurement": "in"})
    await _setup(hass, rain_sensor="sensor.rain_week", rain_sensor_type="weekly")
    assert float(_state(hass, "sensor.yard_rain_this_week")) == 0.4

    await _go_to(hass, freezer, _local(2026, 12, 7, 6, 0, 0))
    assert float(_state(hass, REMAINING)) == pytest.approx(8, abs=0.02)


async def test_rain_meets_goal_skips_zone(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, outputs
) -> None:
    """With the goal met by rain, the lawn is skipped and the next zone runs."""
    freezer.move_to(_local(2026, 12, 7, 5, 0))
    hass.states.async_set("sensor.rain_week", "30", {"unit_of_measurement": "mm"})
    await _setup(hass, rain_sensor="sensor.rain_week", rain_sensor_type="weekly")

    await _go_to(hass, freezer, _local(2026, 12, 7, 6, 0, 0))
    assert _state(hass, "switch.lawn") == "off"
    assert _state(hass, "switch.front") == "on"


async def test_daily_rain_sensor_adds_up(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, outputs
) -> None:
    """A daily sensor's highest reading each day is added up for the week."""
    freezer.move_to(_local(2026, 12, 6, 10, 0))  # Sunday, first day of week
    hass.states.async_set("sensor.rain_today", "0.1", {"unit_of_measurement": "in"})
    await _setup(hass, rain_sensor="sensor.rain_today", rain_sensor_type="daily")
    hass.states.async_set("sensor.rain_today", "0.25", {"unit_of_measurement": "in"})
    await hass.async_block_till_done()

    await _go_to(hass, freezer, _local(2026, 12, 7, 0, 0, 5))
    hass.states.async_set("sensor.rain_today", "0", {"unit_of_measurement": "in"})
    hass.states.async_set("sensor.rain_today", "0.15", {"unit_of_measurement": "in"})
    await hass.async_block_till_done()
    await _tick(hass, freezer, minutes=1)
    assert float(_state(hass, "sensor.yard_rain_this_week")) == pytest.approx(0.4)

    # Next Sunday a new week starts.
    await _go_to(hass, freezer, _local(2026, 12, 13, 0, 1, 0))
    hass.states.async_set("sensor.rain_today", "0", {"unit_of_measurement": "in"})
    await hass.async_block_till_done()
    await _tick(hass, freezer, minutes=1)
    assert float(_state(hass, "sensor.yard_rain_this_week")) == 0


async def test_cap_and_goal_can_raise_max(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, outputs
) -> None:
    """6 in/week needs 80 minute runs: capped at 30 unless raising is allowed."""
    freezer.move_to(_local(2026, 12, 7, 5, 0))
    entry = await _setup(hass, lawn={"weekly_goal_in": 6.0})
    assert hass.states.get(WATER).attributes["goal_capped"] is True
    await _go_to(hass, freezer, _local(2026, 12, 7, 6, 0, 0))
    assert float(_state(hass, REMAINING)) == pytest.approx(30, abs=0.02)
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_goal_can_raise_max(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, outputs
) -> None:
    """With raising allowed the run goes to 80 minutes, under the hard limit."""
    freezer.move_to(_local(2026, 12, 7, 5, 0))
    await _setup(hass, lawn={"weekly_goal_in": 6.0, "goal_can_raise_max": True})
    assert hass.states.get(WATER).attributes["goal_capped"] is False
    await _go_to(hass, freezer, _local(2026, 12, 7, 6, 0, 0))
    assert float(_state(hass, REMAINING)) == pytest.approx(80, abs=0.02)


async def test_rate_in_per_minute(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, outputs
) -> None:
    """A rate in inches per minute is converted to inches per hour."""
    freezer.move_to(_local(2026, 12, 7, 5, 0))
    await _setup(hass, lawn={"delivery_rate": 0.025, "rate_unit": "in_min"})
    # 0.333 in at 1.5 in/hr is 13.3 minutes.
    assert hass.states.get(WATER).attributes["minutes_per_run"] == pytest.approx(
        13.3, abs=0.05
    )


async def test_delivered_survives_restart_and_resets_weekly(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, outputs
) -> None:
    """Delivered water is saved, and starts again from zero each week."""
    freezer.move_to(_local(2026, 12, 7, 12, 0))
    entry = await _setup(hass)
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.yard_run_lawn_days"}, blocking=True
    )
    # Manual run of the program: 1 in over this run, Wed and Fri.
    await _tick(hass, freezer, minutes=60)
    delivered = float(_state(hass, WATER))
    assert delivered == pytest.approx(0.333, abs=0.01)

    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert float(_state(hass, WATER)) == pytest.approx(delivered)

    await _go_to(hass, freezer, _local(2026, 12, 13, 0, 0, 30))
    await _tick(hass, freezer, minutes=1)
    assert float(_state(hass, WATER)) == 0


async def test_depth_zone_needs_rate(hass: HomeAssistant, outputs) -> None:
    """A depth goal zone without a delivery rate is refused."""
    entry = MockConfigEntry(
        domain=DOMAIN, title="Yard", options={"week_start": "sun", "zones": []}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "add_zone"}
    )
    zone = {k: v for k, v in LAWN.items() if k != "id"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**zone, "delivery_rate": 0}
    )
    assert result["errors"] == {"delivery_rate": "rate_required"}
    result = await hass.config_entries.options.async_configure(result["flow_id"], zone)
    assert entry.options["zones"][0]["depth_goal"] is True
