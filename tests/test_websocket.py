"""Tests for the dashboard card websocket commands."""

from __future__ import annotations

from datetime import datetime

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util


def _local(*args) -> datetime:
    return datetime(*args, tzinfo=dt_util.get_default_time_zone())


async def test_controllers_and_schedule_times(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, outputs, hass_ws_client
) -> None:
    """The schedule shows each zone's start and stop time."""
    # Connect first: the test login token is only valid near the real time.
    client = await hass_ws_client(hass)
    freezer.move_to(_local(2027, 1, 4, 5, 0))
    from .test_programs import _setup

    entry = await _setup(hass)
    await client.send_json_auto_id({"type": "sprinkler_timer/controllers"})
    msg = await client.receive_json()
    assert msg["success"]
    [data] = msg["result"]["controllers"]
    assert data["entry_id"] == entry.entry_id
    assert data["name"] == "Yard"
    assert data["status"] == "idle"
    assert [z["name"] for z in data["zones"]] == ["Front lawn", "Back lawn", "Garden"]
    assert data["zones"][2]["max_minutes"] == 20

    morning = data["programs"][0]
    assert morning["switch_entity"] == "switch.yard_morning_enabled"
    # 05:30 front 10 min, 5 s gap, back 15 min, 5 s gap, garden capped at 20.
    assert [
        (s["zone"], s["start"], s["end"], s["minutes"]) for s in morning["steps"]
    ] == [
        ("Front lawn", "05:30", "05:40", 10),
        ("Back lawn", "05:40", "05:55", 15),
        ("Garden", "05:55", "06:15", 20),
    ]


async def test_run_zone_with_custom_minutes_and_stop(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, outputs, hass_ws_client
) -> None:
    """The card can run a zone for a custom time, stop it, and stop all."""
    client = await hass_ws_client(hass)
    freezer.move_to(_local(2027, 1, 5, 12, 0))
    from .test_programs import _setup

    entry = await _setup(hass)

    await client.send_json_auto_id(
        {"type": "sprinkler_timer/subscribe", "entry_id": entry.entry_id}
    )
    assert (await client.receive_json())["success"]
    first = await client.receive_json()
    assert first["event"]["status"] == "idle"

    await client.send_json_auto_id(
        {
            "type": "sprinkler_timer/run_zone",
            "entry_id": entry.entry_id,
            "zone_id": "z1",
            "minutes": 3,
        }
    )
    events = []
    while True:
        msg = await client.receive_json()
        if msg.get("type") == "result":
            assert msg["success"]
            break
        events.append(msg["event"])
    assert hass.states.get("switch.front").state == "on"
    assert events[-1]["status"] == "running"
    front = events[-1]["zones"][0]
    assert front["running"] is True
    assert front["remaining_seconds"] == 180

    await client.send_json_auto_id(
        {
            "type": "sprinkler_timer/stop_zone",
            "entry_id": entry.entry_id,
            "zone_id": "z1",
        }
    )
    while (msg := await client.receive_json()).get("type") != "result":
        pass
    assert msg["success"]
    assert hass.states.get("switch.front").state == "off"

    await client.send_json_auto_id(
        {
            "type": "sprinkler_timer/run_program",
            "entry_id": entry.entry_id,
            "program_id": "p2",
        }
    )
    while (msg := await client.receive_json()).get("type") != "result":
        pass
    assert hass.states.get("switch.back").state == "on"

    await client.send_json_auto_id(
        {"type": "sprinkler_timer/stop_all", "entry_id": entry.entry_id}
    )
    while (msg := await client.receive_json()).get("type") != "result":
        pass
    assert hass.states.get("switch.back").state == "off"


async def test_unknown_controller(hass: HomeAssistant, hass_ws_client) -> None:
    """Commands for an unknown controller return an error."""
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "sprinkler_timer", {})
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {"type": "sprinkler_timer/run_zone", "entry_id": "nope", "zone_id": "z1"}
    )
    msg = await client.receive_json()
    assert not msg["success"]
