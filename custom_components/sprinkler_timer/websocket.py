"""Websocket commands used by the Sprinkler Timer dashboard cards."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.util import dt as dt_util

from .const import DEFAULT_MULTIPLIER, DOMAIN, signal_update
from .controller import SprinklerController
from .models import Program


@callback
def async_register_websocket(hass: HomeAssistant) -> None:
    """Register the card commands."""
    websocket_api.async_register_command(hass, ws_controllers)
    websocket_api.async_register_command(hass, ws_subscribe)
    websocket_api.async_register_command(hass, ws_run_zone)
    websocket_api.async_register_command(hass, ws_stop_zone)
    websocket_api.async_register_command(hass, ws_run_program)
    websocket_api.async_register_command(hass, ws_stop_all)


def _controller(hass: HomeAssistant, entry_id: str) -> SprinklerController:
    entry = hass.config_entries.async_get_entry(entry_id)
    if (
        entry is None
        or entry.domain != DOMAIN
        or entry.state is not ConfigEntryState.LOADED
    ):
        raise HomeAssistantError(f"Controller {entry_id} is not loaded")
    return entry.runtime_data


def _entity_id(registry: er.EntityRegistry, domain: str, unique_id: str) -> str | None:
    return registry.async_get_entity_id(domain, DOMAIN, unique_id)


def _program_plan(
    controller: SprinklerController, program: Program
) -> list[dict[str, Any]]:
    """Return each zone's start and stop clock time for one program start."""
    multiplier = controller.multipliers.get(program.id, DEFAULT_MULTIPLIER)
    today = dt_util.now().date()
    clock = datetime.combine(today, program.start_time)
    steps: list[dict[str, Any]] = []
    for step in program.sequence:
        zone = controller.zones.get(step.zone_id)
        if zone is None or not zone.enabled:
            continue
        if zone.uses_depth:
            plan = controller.depth_plan(zone)
            if plan is None or plan.minutes_per_run is None:
                minutes = 0.0
            else:
                minutes = min(plan.minutes_per_run, zone.cap_minutes)
        else:
            minutes = min(step.minutes * multiplier, zone.cap_minutes)
        if minutes <= 0:
            steps.append(
                {
                    "zone_id": zone.id,
                    "zone": zone.name,
                    "minutes": 0,
                    "start": None,
                    "end": None,
                    "depth": zone.uses_depth,
                }
            )
            continue
        if steps and any(s["start"] for s in steps):
            clock += timedelta(seconds=program.gap_seconds)
        end = clock + timedelta(minutes=minutes)
        steps.append(
            {
                "zone_id": zone.id,
                "zone": zone.name,
                "minutes": round(minutes, 1),
                "start": clock.time().isoformat(timespec="minutes"),
                "end": end.time().isoformat(timespec="minutes"),
                "depth": zone.uses_depth,
            }
        )
        clock = end
    return steps


def controller_data(hass: HomeAssistant, entry_id: str) -> dict[str, Any]:
    """Return everything the cards show for one controller."""
    entry = hass.config_entries.async_get_entry(entry_id)
    controller = _controller(hass, entry_id)
    registry = er.async_get(hass)
    active = controller.active_zone
    remaining = controller.seconds_remaining

    zones = []
    for zone in controller.zones.values():
        state = hass.states.get(zone.entity_id)
        zones.append(
            {
                "id": zone.id,
                "name": zone.name,
                "entity_id": zone.entity_id,
                "enabled": zone.enabled,
                "manual_minutes": zone.manual_minutes,
                "max_minutes": zone.cap_minutes,
                "depth": zone.uses_depth,
                "state": state.state if state else None,
                "running": active is not None and active.id == zone.id,
                "remaining_seconds": (
                    round(remaining)
                    if active is not None and active.id == zone.id and remaining
                    else None
                ),
                "queued": any(run.zone_id == zone.id for run in controller.queue),
            }
        )

    programs = []
    for program in controller.programs.values():
        next_start = controller.program_next_start(program.id)
        programs.append(
            {
                "id": program.id,
                "name": program.name,
                "days": list(program.days),
                "start_time": program.start_time.isoformat(timespec="minutes"),
                "gap_seconds": program.gap_seconds,
                "enabled": controller.program_enabled.get(program.id, True),
                "multiplier": controller.multipliers.get(
                    program.id, DEFAULT_MULTIPLIER
                ),
                "next_start": next_start.isoformat() if next_start else None,
                "switch_entity": _entity_id(
                    registry, "switch", f"{entry_id}_program_{program.id}_enabled"
                ),
                "multiplier_entity": _entity_id(
                    registry, "number", f"{entry_id}_program_{program.id}_multiplier"
                ),
                "running": controller.active is not None
                and controller.active.program_id == program.id,
                "steps": _program_plan(controller, program),
            }
        )

    next_run = controller.next_run
    return {
        "entry_id": entry_id,
        "name": entry.title if entry else entry_id,
        "status": controller.status,
        "enabled": controller.enabled,
        "current_zone": active.name if active else None,
        "remaining_seconds": round(remaining) if remaining is not None else None,
        "next_run": next_run.isoformat() if next_run else None,
        "status_entity": _entity_id(registry, "sensor", f"{entry_id}_status"),
        "zones": zones,
        "programs": programs,
    }


@websocket_api.websocket_command(
    {
        vol.Required("type"): "sprinkler_timer/controllers",
        vol.Optional("entry_id"): str,
    }
)
@callback
def ws_controllers(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """Return data for one or all loaded controllers."""
    connection.send_result(
        msg["id"],
        {
            "controllers": [
                controller_data(hass, entry_id)
                for entry_id in _loaded_entry_ids(hass, msg.get("entry_id"))
            ]
        },
    )


def _loaded_entry_ids(hass: HomeAssistant, entry_id: str | None) -> list[str]:
    return [
        entry.entry_id
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.state is ConfigEntryState.LOADED and entry_id in (None, entry.entry_id)
    ]


@websocket_api.websocket_command(
    {
        vol.Required("type"): "sprinkler_timer/subscribe",
        vol.Required("entry_id"): str,
    }
)
@callback
def ws_subscribe(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """Send a controller's data now and again whenever it changes."""
    entry_id = msg["entry_id"]
    try:
        data = controller_data(hass, entry_id)
    except HomeAssistantError as err:
        connection.send_error(msg["id"], "not_loaded", str(err))
        return

    @callback
    def _send() -> None:
        try:
            connection.send_message(
                websocket_api.event_message(msg["id"], controller_data(hass, entry_id))
            )
        except HomeAssistantError:
            pass

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(
        hass, signal_update(entry_id), _send
    )
    connection.send_result(msg["id"])
    connection.send_message(websocket_api.event_message(msg["id"], data))


@websocket_api.websocket_command(
    {
        vol.Required("type"): "sprinkler_timer/run_zone",
        vol.Required("entry_id"): str,
        vol.Required("zone_id"): str,
        vol.Optional("minutes"): vol.All(vol.Coerce(float), vol.Range(min=0.1)),
    }
)
@websocket_api.async_response
async def ws_run_zone(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """Run a zone now, for its manual time or the minutes given."""
    try:
        await _controller(hass, msg["entry_id"]).async_run_zone(
            msg["zone_id"], msg.get("minutes")
        )
    except HomeAssistantError as err:
        connection.send_error(msg["id"], "run_failed", str(err))
        return
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "sprinkler_timer/stop_zone",
        vol.Required("entry_id"): str,
        vol.Required("zone_id"): str,
    }
)
@websocket_api.async_response
async def ws_stop_zone(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """Stop a zone that is running or waiting to run."""
    try:
        await _controller(hass, msg["entry_id"]).async_stop_zone(msg["zone_id"])
    except HomeAssistantError as err:
        connection.send_error(msg["id"], "stop_failed", str(err))
        return
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "sprinkler_timer/run_program",
        vol.Required("entry_id"): str,
        vol.Required("program_id"): str,
    }
)
@websocket_api.async_response
async def ws_run_program(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """Run a program now."""
    try:
        await _controller(hass, msg["entry_id"]).async_run_program(msg["program_id"])
    except HomeAssistantError as err:
        connection.send_error(msg["id"], "run_failed", str(err))
        return
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "sprinkler_timer/stop_all",
        vol.Required("entry_id"): str,
    }
)
@websocket_api.async_response
async def ws_stop_all(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """Stop everything on a controller."""
    try:
        await _controller(hass, msg["entry_id"]).async_stop_all()
    except HomeAssistantError as err:
        connection.send_error(msg["id"], "stop_failed", str(err))
        return
    connection.send_result(msg["id"])
