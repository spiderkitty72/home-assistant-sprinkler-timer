"""Tests for programs and scheduling."""

from __future__ import annotations

from datetime import datetime, timedelta

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

STATUS = "sensor.yard_status"
NEXT_RUN = "sensor.yard_next_run"


def _state(hass: HomeAssistant, entity_id: str) -> str:
    return hass.states.get(entity_id).state


def _on(hass: HomeAssistant) -> list[str]:
    return [
        e
        for e in ("switch.front", "switch.back", "valve.garden")
        if _state(hass, e) in ("on", "open")
    ]


async def _go_to(hass: HomeAssistant, freezer: FrozenDateTimeFactory, when) -> None:
    freezer.move_to(when)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def _tick(hass, freezer, **delta) -> None:
    freezer.tick(timedelta(**delta))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


def _local(*args) -> datetime:
    return datetime(*args, tzinfo=dt_util.get_default_time_zone())


async def test_program_runs_sequence_on_schedule(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, outputs
) -> None:
    """Morning runs its zones in order on a Monday, with gaps and caps."""
    # 2026-12-07 is a Monday.
    freezer.move_to(_local(2026, 12, 7, 5, 0, 0))

    await _setup(hass)
    assert dt_util.parse_datetime(_state(hass, NEXT_RUN)) == _local(2026, 12, 7, 5, 30)

    await _go_to(hass, freezer, _local(2026, 12, 7, 5, 30, 0))
    assert _on(hass) == ["switch.front"]
    assert hass.states.get(STATUS).attributes["current_program"] == "Morning"

    await _tick(hass, freezer, minutes=10, seconds=1)
    assert _on(hass) == []  # 5 second gap
    assert _state(hass, STATUS) == "running"
    await _tick(hass, freezer, seconds=5)
    assert _on(hass) == ["switch.back"]

    # Evening comes due at 05:40 while Morning is running: it is queued.
    await _tick(hass, freezer, minutes=15)
    await _tick(hass, freezer, seconds=5)
    assert _on(hass) == ["valve.garden"]
    # Garden asked for 25 minutes but is capped at its 20 minute max.
    assert float(_state(hass, "sensor.yard_time_remaining")) <= 20
    assert hass.states.get(STATUS).attributes["queue"] == ["Back lawn"]

    await _tick(hass, freezer, minutes=20, seconds=1)
    await _tick(hass, freezer, seconds=1)
    assert _on(hass) == ["switch.back"]
    assert hass.states.get(STATUS).attributes["current_program"] == "Evening"
    await _tick(hass, freezer, minutes=3, seconds=1)
    assert _on(hass) == []
    assert _state(hass, STATUS) == "idle"

    # Next run is Wednesday morning.
    assert dt_util.parse_datetime(_state(hass, NEXT_RUN)) == _local(2026, 12, 9, 5, 30)


async def _setup(hass: HomeAssistant):
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    from custom_components.sprinkler_timer.const import DOMAIN

    from .conftest import PROGRAMS, ZONES

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Yard",
        options={"week_start": "sun", "zones": ZONES, "programs": PROGRAMS},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_program_not_run_on_other_days(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, outputs
) -> None:
    """Morning does not run on a Tuesday."""
    freezer.move_to(_local(2026, 12, 8, 5, 0, 0))
    await _setup(hass)
    await _go_to(hass, freezer, _local(2026, 12, 8, 5, 30, 0))
    assert _on(hass) == []


async def test_disabled_program_and_controller(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, outputs
) -> None:
    """Switches stop schedules; run buttons still work."""
    freezer.move_to(_local(2026, 12, 7, 5, 0, 0))
    await _setup(hass)

    await hass.services.async_call(
        "switch",
        "turn_off",
        {"entity_id": "switch.yard_morning_enabled"},
        blocking=True,
    )
    assert _state(hass, "switch.yard_morning_enabled") == "off"
    # Next run skips Morning and shows Evening.
    assert hass.states.get(NEXT_RUN).attributes["program"] == "Evening"
    await _go_to(hass, freezer, _local(2026, 12, 7, 5, 30, 0))
    assert _on(hass) == []

    await hass.services.async_call(
        "switch",
        "turn_off",
        {"entity_id": "switch.yard_schedules_enabled"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert _state(hass, NEXT_RUN) == "unknown"
    await _go_to(hass, freezer, _local(2026, 12, 7, 5, 40, 0))
    assert _on(hass) == []

    await hass.services.async_call(
        "button", "press", {"entity_id": "button.yard_run_morning"}, blocking=True
    )
    await hass.async_block_till_done()
    assert _on(hass) == ["switch.front"]


async def test_multiplier_scales_run_times(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, outputs
) -> None:
    """A 1.5x multiplier turns 10 minutes into 15."""
    freezer.move_to(_local(2026, 12, 7, 5, 0, 0))
    await _setup(hass)
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.yard_morning_multiplier", "value": 1.5},
        blocking=True,
    )
    assert float(_state(hass, "number.yard_morning_multiplier")) == 1.5

    await _go_to(hass, freezer, _local(2026, 12, 7, 5, 30, 0))
    assert float(_state(hass, "sensor.yard_time_remaining")) == 15


async def test_run_program_interrupts_manual_zone(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, outputs
) -> None:
    """Run program now goes first; the interrupted zone resumes after."""
    freezer.move_to(_local(2026, 12, 8, 12, 0, 0))
    await _setup(hass)
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.yard_run_garden"}, blocking=True
    )
    await _tick(hass, freezer, minutes=5)
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.yard_run_evening"}, blocking=True
    )
    await hass.async_block_till_done()
    assert _on(hass) == ["switch.back"]
    assert hass.states.get(STATUS).attributes["queue"] == ["Garden"]

    await _tick(hass, freezer, minutes=3, seconds=1)
    assert _on(hass) == ["valve.garden"]


async def test_add_and_edit_program_flow(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, outputs
) -> None:
    """Programs are added and edited through the options flow."""
    freezer.move_to(_local(2026, 12, 8, 12, 0, 0))
    entry = await _setup(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert "add_program" in result["menu_options"]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "add_program"}
    )
    assert result["step_id"] == "program"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "name": "Morning",
            "days": ["sat"],
            "start_time": "06:00:00",
            "zones": ["z3"],
            "gap_seconds": 5,
        },
    )
    assert result["errors"] == {"name": "program_name_exists"}

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "name": "Weekend",
            "days": ["sun", "sat"],
            "start_time": "06:00:00",
            "zones": ["z3", "z1"],
            "gap_seconds": 10,
        },
    )
    assert result["step_id"] == "program_minutes"
    assert result["description_placeholders"] == {"order": "Garden, Front lawn"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"Garden": 12, "Front lawn": 8}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    weekend = entry.options["programs"][-1]
    assert weekend["days"] == ["sun", "sat"]
    assert weekend["sequence"] == [
        {"zone_id": "z3", "minutes": 12},
        {"zone_id": "z1", "minutes": 8},
    ]
    assert hass.states.get("switch.yard_weekend_enabled") is not None
    assert hass.states.get("button.yard_run_weekend") is not None
    assert hass.states.get("number.yard_weekend_multiplier") is not None

    # Edit: drop Garden.
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "edit_program"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"program": weekend["id"]}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "name": "Weekend",
            "days": ["sat"],
            "start_time": "07:00:00",
            "zones": ["z1"],
            "gap_seconds": 10,
        },
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"Front lawn": 9}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    weekend = entry.options["programs"][-1]
    assert weekend["start_time"] == "07:00:00"
    assert weekend["sequence"] == [{"zone_id": "z1", "minutes": 9}]

    # Remove it.
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "remove_program"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"programs": [weekend["id"]]}
    )
    await hass.async_block_till_done()
    assert len(entry.options["programs"]) == 2
    assert hass.states.get("button.yard_run_weekend") is None


async def test_switches_and_multiplier_restored(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, outputs
) -> None:
    """Program switches and multipliers keep their values over a restart."""
    from homeassistant.core import State
    from pytest_homeassistant_custom_component.common import (
        mock_restore_cache_with_extra_data,
    )

    mock_restore_cache_with_extra_data(
        hass,
        [
            (State("switch.yard_morning_enabled", "off"), {}),
            (
                State("number.yard_evening_multiplier", "2.0"),
                {
                    "native_value": 2.0,
                    "native_min_value": 0.1,
                    "native_max_value": 3.0,
                    "native_step": 0.1,
                    "native_unit_of_measurement": "x",
                },
            ),
        ],
    )
    freezer.move_to(_local(2026, 12, 7, 5, 0, 0))
    entry = await _setup(hass)
    controller = entry.runtime_data
    assert controller.program_enabled["p1"] is False
    assert controller.multipliers["p2"] == 2.0
    assert _state(hass, "switch.yard_morning_enabled") == "off"
