"""Tests for the run engine, buttons and sensors."""

from __future__ import annotations

from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.sprinkler_timer.const import DOMAIN, SOURCE_PROGRAM
from custom_components.sprinkler_timer.models import ZoneRun

from .conftest import ZONES

STATUS = "sensor.yard_status"
REMAINING = "sensor.yard_time_remaining"


async def _press(hass: HomeAssistant, entity_id: str) -> None:
    await hass.services.async_call(
        "button", "press", {"entity_id": entity_id}, blocking=True
    )
    await hass.async_block_till_done()


async def _advance(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, minutes: float
) -> None:
    freezer.tick(timedelta(minutes=minutes))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


def _state(hass: HomeAssistant, entity_id: str) -> str:
    return hass.states.get(entity_id).state


async def test_entities_created(hass: HomeAssistant, controller_entry) -> None:
    """Sensors and buttons exist for the controller and each zone."""
    assert _state(hass, STATUS) == "idle"
    assert _state(hass, REMAINING) == "unknown"
    for entity_id in (
        "button.yard_stop_all",
        "button.yard_skip_zone",
        "button.yard_run_front_lawn",
        "button.yard_run_back_lawn",
        "button.yard_run_garden",
    ):
        assert hass.states.get(entity_id) is not None, entity_id


async def test_run_zone_for_manual_minutes(
    hass: HomeAssistant, controller_entry, freezer: FrozenDateTimeFactory
) -> None:
    """A zone runs for its manual minutes and then turns off."""
    await _press(hass, "button.yard_run_front_lawn")
    assert _state(hass, "switch.front") == "on"
    assert _state(hass, STATUS) == "running"
    assert hass.states.get(STATUS).attributes["current_zone"] == "Front lawn"
    assert float(_state(hass, REMAINING)) == 10

    await _advance(hass, freezer, 9.5)
    assert _state(hass, "switch.front") == "on"

    await _advance(hass, freezer, 1)
    assert _state(hass, "switch.front") == "off"
    assert _state(hass, STATUS) == "idle"


async def test_max_run_time_caps_manual_run(
    hass: HomeAssistant, controller_entry, freezer: FrozenDateTimeFactory
) -> None:
    """Garden asks for 45 minutes but its max run time is 20."""
    await _press(hass, "button.yard_run_garden")
    assert _state(hass, "valve.garden") == "open"
    assert float(_state(hass, REMAINING)) == 20

    await _advance(hass, freezer, 20.5)
    assert _state(hass, "valve.garden") == "closed"


async def test_manual_run_interrupts_and_resumes(
    hass: HomeAssistant, controller_entry, freezer: FrozenDateTimeFactory
) -> None:
    """Only one zone is on; the interrupted zone resumes afterwards."""
    await _press(hass, "button.yard_run_front_lawn")
    await _advance(hass, freezer, 2)

    await _press(hass, "button.yard_run_back_lawn")
    assert _state(hass, "switch.front") == "off"
    assert _state(hass, "switch.back") == "on"
    assert hass.states.get(STATUS).attributes["queue"] == ["Front lawn"]

    await _advance(hass, freezer, 5.1)
    assert _state(hass, "switch.back") == "off"
    assert _state(hass, "switch.front") == "on"
    assert 7.5 < float(_state(hass, REMAINING)) <= 8

    await _advance(hass, freezer, 8)
    assert _state(hass, "switch.front") == "off"
    assert _state(hass, STATUS) == "idle"


async def test_hand_switched_zone_wins(
    hass: HomeAssistant, controller_entry, freezer: FrozenDateTimeFactory
) -> None:
    """A zone switched on by hand is left on and the run pauses."""
    await _press(hass, "button.yard_run_front_lawn")
    await _advance(hass, freezer, 3)

    hass.states.async_set("switch.back", "on")
    await hass.async_block_till_done()
    assert _state(hass, "switch.back") == "on"
    assert _state(hass, "switch.front") == "off"
    assert _state(hass, STATUS) == "paused"

    # Time passes while paused; nothing is switched by the timer.
    await _advance(hass, freezer, 30)
    assert _state(hass, "switch.back") == "on"
    assert _state(hass, "switch.front") == "off"

    hass.states.async_set("switch.back", "off")
    await hass.async_block_till_done()
    assert _state(hass, "switch.front") == "on"
    assert _state(hass, STATUS) == "running"
    assert 6.5 < float(_state(hass, REMAINING)) <= 7


async def test_hand_switched_zone_with_nothing_running(
    hass: HomeAssistant, controller_entry
) -> None:
    """Switching a zone on by hand while idle is left alone."""
    hass.states.async_set("switch.back", "on")
    await hass.async_block_till_done()
    assert _state(hass, "switch.back") == "on"
    assert _state(hass, STATUS) == "idle"


async def test_active_zone_turned_off_by_hand(
    hass: HomeAssistant, controller_entry
) -> None:
    """Turning the running zone off by hand ends that run."""
    await _press(hass, "button.yard_run_front_lawn")
    hass.states.async_set("switch.front", "off")
    await hass.async_block_till_done()
    assert _state(hass, STATUS) == "idle"
    assert _state(hass, REMAINING) == "unknown"


async def test_stop_all(hass: HomeAssistant, controller_entry) -> None:
    """Stop all turns everything off and clears the queue."""
    await _press(hass, "button.yard_run_front_lawn")
    await _press(hass, "button.yard_run_back_lawn")
    await _press(hass, "button.yard_stop_all")
    assert _state(hass, "switch.front") == "off"
    assert _state(hass, "switch.back") == "off"
    assert _state(hass, STATUS) == "idle"
    assert hass.states.get(STATUS).attributes["queue"] == []


async def test_skip_with_gap(
    hass: HomeAssistant, controller_entry, freezer: FrozenDateTimeFactory
) -> None:
    """Skip ends the zone; the next one starts after its gap."""
    controller = controller_entry.runtime_data
    await controller.async_enqueue(
        [
            ZoneRun("z1", 600, SOURCE_PROGRAM),
            ZoneRun("z2", 600, SOURCE_PROGRAM, gap_seconds=5),
        ]
    )
    await hass.async_block_till_done()
    assert _state(hass, "switch.front") == "on"

    await _press(hass, "button.yard_skip_zone")
    assert _state(hass, "switch.front") == "off"
    assert _state(hass, "switch.back") == "off"
    assert _state(hass, STATUS) == "running"

    freezer.tick(timedelta(seconds=6))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert _state(hass, "switch.back") == "on"


async def test_disabled_and_unavailable_zones_skipped(
    hass: HomeAssistant, controller_entry
) -> None:
    """Unavailable zones are skipped and the next zone runs."""
    hass.states.async_set("switch.front", "unavailable")
    await hass.async_block_till_done()
    controller = controller_entry.runtime_data
    await controller.async_enqueue(
        [ZoneRun("z1", 600, SOURCE_PROGRAM), ZoneRun("z2", 600, SOURCE_PROGRAM)]
    )
    await hass.async_block_till_done()
    assert _state(hass, "switch.back") == "on"
    assert hass.states.get(STATUS).attributes["current_zone"] == "Back lawn"


async def test_zones_off_at_startup_and_unload(hass: HomeAssistant, outputs) -> None:
    """Every zone is turned off when the controller starts and unloads."""
    hass.states.async_set("switch.front", "on")
    hass.states.async_set("valve.garden", "open")
    entry = MockConfigEntry(
        domain=DOMAIN, title="Yard", options={"week_start": "sun", "zones": ZONES}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert _state(hass, "switch.front") == "off"
    assert _state(hass, "valve.garden") == "closed"

    await _press(hass, "button.yard_run_back_lawn")
    assert _state(hass, "switch.back") == "on"
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert _state(hass, "switch.back") == "off"
