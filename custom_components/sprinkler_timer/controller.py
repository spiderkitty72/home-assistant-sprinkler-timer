"""Run engine for one sprinkler controller.

The engine owns a queue of zone runs and is the only part of the integration
that switches outputs. It keeps to these rules:

* Only one zone is on at a time. The current zone is turned off before the
  next one is turned on.
* Manual always wins. A zone that someone switches on by hand is never turned
  off by the engine; queued and active runs pause until it is off again.
* A manual run from a button interrupts the active run, which resumes with
  its remaining time afterwards.
* Every zone output is turned off when the controller starts.
* Zones that are disabled, missing or unavailable are skipped.

Programs start at their start time on their chosen days while both the
controller and the program are enabled. A program that comes due while
another is running is queued behind it.
"""

from __future__ import annotations

import logging
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from homeassistant.const import (
    ATTR_ENTITY_ID,
    EVENT_HOMEASSISTANT_STARTED,
    STATE_UNAVAILABLE,
)
from homeassistant.core import (
    CALLBACK_TYPE,
    Context,
    Event,
    EventStateChangedData,
    HomeAssistant,
    callback,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_change,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util

from .const import (
    DEFAULT_MULTIPLIER,
    SOURCE_MANUAL,
    SOURCE_PROGRAM,
    STATUS_IDLE,
    STATUS_PAUSED,
    STATUS_RUNNING,
    signal_update,
)
from .models import Program, Zone, ZoneRun
from .water import WaterTracker

_LOGGER = logging.getLogger(__name__)

ON_STATES = {"on", "open", "opening"}
TICK_INTERVAL = timedelta(seconds=10)
# Remember this many of our own service call contexts so that the state
# changes they cause are not mistaken for someone switching a zone by hand.
CONTEXT_HISTORY = 50
# A depth goal run shorter than this is skipped.
MIN_DEPTH_RUN_SECONDS = 30


@dataclass
class DepthPlan:
    """Where a depth goal zone stands this week."""

    goal: float
    rain: float
    delivered: float
    needed: float
    runs_left: int
    inches_per_run: float | None
    minutes_per_run: float | None
    capped: bool


class SprinklerController:
    """Queue and run zones for one controller, one at a time."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry_id: str,
        zones: list[Zone],
        programs: list[Program] | None = None,
        water: WaterTracker | None = None,
    ) -> None:
        """Initialise the controller."""
        self.hass = hass
        self.water = water
        self.entry_id = entry_id
        self.zones: dict[str, Zone] = {zone.id: zone for zone in zones}
        self.programs: dict[str, Program] = {p.id: p for p in programs or []}

        # Set by the controller switch, program switches and multiplier
        # numbers, which restore their values across restarts.
        self.enabled = True
        self.program_enabled: dict[str, bool] = dict.fromkeys(self.programs, True)
        self.multipliers: dict[str, float] = dict.fromkeys(
            self.programs, DEFAULT_MULTIPLIER
        )
        self._by_entity: dict[str, Zone] = {zone.entity_id: zone for zone in zones}

        self.queue: deque[ZoneRun] = deque()
        self.active: ZoneRun | None = None
        self.active_ends: datetime | None = None
        self.active_started: datetime | None = None
        self.in_gap = False
        self.manual_on: set[str] = set()

        self._our_contexts: deque[str] = deque(maxlen=CONTEXT_HISTORY)
        self._run_timer: CALLBACK_TYPE | None = None
        self._gap_timer: CALLBACK_TYPE | None = None
        self._tick_unsub: CALLBACK_TYPE | None = None
        self._unsubs: list[Callable[[], None]] = []

    # ------------------------------------------------------------------
    # Public state

    @property
    def status(self) -> str:
        """Return idle, running or paused."""
        if self.manual_on and (self.active or self.queue):
            return STATUS_PAUSED
        if self.active or self.in_gap or self.queue:
            return STATUS_RUNNING
        return STATUS_IDLE

    @property
    def active_zone(self) -> Zone | None:
        """Return the zone that is on, if any."""
        if self.active is None:
            return None
        return self.zones.get(self.active.zone_id)

    @property
    def seconds_remaining(self) -> float | None:
        """Return seconds left on the active zone."""
        if self.active_ends is None:
            return None
        return max(0.0, (self.active_ends - dt_util.utcnow()).total_seconds())

    @property
    def active_program(self) -> Program | None:
        """Return the program the active zone belongs to, if any."""
        if self.active is None or self.active.program_id is None:
            return None
        return self.programs.get(self.active.program_id)

    def program_next_start(self, program_id: str) -> datetime | None:
        """Return when a program will next start on its own."""
        program = self.programs.get(program_id)
        if program is None or not self.program_enabled.get(program_id, True):
            return None
        return program.next_start(dt_util.now())

    @property
    def next_run(self) -> datetime | None:
        """Return when the next scheduled program starts."""
        if not self.enabled:
            return None
        starts = [
            start
            for program_id in self.programs
            if (start := self.program_next_start(program_id)) is not None
        ]
        return min(starts, default=None)

    @property
    def queued_zone_names(self) -> list[str]:
        """Return the names of zones waiting to run, in order."""
        return [
            self.zones[run.zone_id].name
            for run in self.queue
            if run.zone_id in self.zones
        ]

    # ------------------------------------------------------------------
    # Lifecycle

    async def async_start(self) -> None:
        """Start watching zones and make sure every output is off."""
        if self.water is not None:
            await self.water.async_load()
        if self._by_entity:
            self._unsubs.append(
                async_track_state_change_event(
                    self.hass, list(self._by_entity), self._async_zone_changed
                )
            )

        for program in self.programs.values():
            self._unsubs.append(
                async_track_time_change(
                    self.hass,
                    self._async_program_due(program.id),
                    hour=program.start_time.hour,
                    minute=program.start_time.minute,
                    second=program.start_time.second,
                )
            )

        if self.hass.is_running:
            await self._async_all_off()
        else:

            async def _on_started(_event: Event) -> None:
                await self._async_all_off()

            self._unsubs.append(
                self.hass.bus.async_listen_once(
                    EVENT_HOMEASSISTANT_STARTED, _on_started
                )
            )

    async def async_shutdown(self) -> None:
        """Stop the engine and turn every zone off."""
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        self._cancel_timers()
        self._record_delivered()
        self.queue.clear()
        self.active = None
        self.active_ends = None
        self.active_started = None
        self.in_gap = False
        await self._async_all_off()
        if self.water is not None:
            await self.water.async_unload()

    # ------------------------------------------------------------------
    # Depth goals

    def scheduled_runs_left(self, zone_id: str) -> int:
        """Count this zone's scheduled runs from now until the week ends."""
        if self.water is None or not self.enabled:
            return 0
        now = dt_util.now()
        end = self.water.next_week_start()
        count = 0
        for program in self.programs.values():
            if not self.program_enabled.get(program.id, True):
                continue
            per_start = sum(1 for step in program.sequence if step.zone_id == zone_id)
            if per_start:
                count += per_start * len(program.starts_between(now, end))
        return count

    def depth_plan(self, zone: Zone, *, starting_now: bool = False) -> DepthPlan | None:
        """Work out how much a depth goal zone should water per run."""
        if not zone.uses_depth or self.water is None:
            return None
        rain = self.water.rain_this_week
        delivered = self.water.delivered(zone.id)
        needed = max(0.0, zone.weekly_goal_in - rain - delivered)
        runs_left = self.scheduled_runs_left(zone.id) + (1 if starting_now else 0)
        if runs_left == 0:
            return DepthPlan(
                zone.weekly_goal_in, rain, delivered, needed, 0, None, None, False
            )
        per_run = needed / runs_left
        minutes = zone.minutes_for_inches(per_run)
        return DepthPlan(
            goal=zone.weekly_goal_in,
            rain=rain,
            delivered=delivered,
            needed=needed,
            runs_left=runs_left,
            inches_per_run=per_run,
            minutes_per_run=minutes,
            capped=minutes > zone.cap_minutes,
        )

    def _depth_seconds(self, zone: Zone, *, starting_now: bool) -> float:
        plan = self.depth_plan(zone, starting_now=starting_now)
        if plan is None or plan.minutes_per_run is None:
            return 0.0
        if plan.capped:
            _LOGGER.warning(
                "Zone %s needs %.1f minutes to reach its weekly goal but is "
                "capped at %.0f minutes",
                zone.name,
                plan.minutes_per_run,
                zone.cap_minutes,
            )
        return zone.capped_seconds(plan.minutes_per_run)

    def _record_delivered(self) -> None:
        """Count the water the active run put down."""
        zone = self.active_zone
        if (
            zone is None
            or self.water is None
            or not zone.uses_depth
            or self.active_started is None
        ):
            return
        seconds = (dt_util.utcnow() - self.active_started).total_seconds()
        if self.active is not None:
            seconds = min(seconds, self.active.seconds)
        hours = seconds / 3600
        self.water.add_delivered(zone.id, hours * zone.rate_in_per_hour)

    # ------------------------------------------------------------------
    # Commands

    async def async_run_zone(self, zone_id: str, minutes: float | None = None) -> None:
        """Run one zone now, interrupting whatever is running."""
        zone = self.zones.get(zone_id)
        if zone is None:
            raise HomeAssistantError(f"Unknown zone {zone_id}")
        run_minutes = zone.manual_minutes if minutes is None else minutes
        run = ZoneRun(zone.id, zone.capped_seconds(run_minutes), SOURCE_MANUAL)

        await self._async_interrupt_active()
        self.queue.appendleft(run)
        await self._async_start_next()

    async def async_run_program(self, program_id: str) -> None:
        """Run a program now, ahead of anything queued.

        This is a manual run: it ignores the program's days and the enabled
        switches, and interrupts the active zone, which resumes afterwards.
        """
        program = self.programs.get(program_id)
        if program is None:
            raise HomeAssistantError(f"Unknown program {program_id}")
        runs = self._program_runs(program, SOURCE_MANUAL)
        if not runs:
            return
        await self._async_interrupt_active()
        self.queue.extendleft(reversed(runs))
        await self._async_start_next()

    def set_enabled(self, enabled: bool) -> None:
        """Turn scheduling on or off for the whole controller."""
        self.enabled = enabled
        self._notify()

    def set_program_enabled(self, program_id: str, enabled: bool) -> None:
        """Turn a program's schedule on or off."""
        self.program_enabled[program_id] = enabled
        self._notify()

    def set_multiplier(self, program_id: str, multiplier: float) -> None:
        """Set a program's multiplier for basic zones."""
        self.multipliers[program_id] = multiplier
        self._notify()

    def _program_runs(self, program: Program, source: str) -> list[ZoneRun]:
        """Turn a program's sequence into zone runs."""
        multiplier = self.multipliers.get(program.id, DEFAULT_MULTIPLIER)
        runs: list[ZoneRun] = []
        for step in program.sequence:
            zone = self.zones.get(step.zone_id)
            if zone is None or not zone.enabled:
                continue
            if zone.uses_depth:
                # Worked out again just before the zone starts.
                seconds = self._depth_seconds(zone, starting_now=True)
                seconds = max(seconds, MIN_DEPTH_RUN_SECONDS)
            else:
                seconds = zone.capped_seconds(step.minutes * multiplier)
            if seconds <= 0:
                continue
            runs.append(
                ZoneRun(
                    zone.id,
                    seconds,
                    source,
                    gap_seconds=program.gap_seconds if runs else 0.0,
                    program_id=program.id,
                    depth=zone.uses_depth,
                )
            )
        return runs

    def _async_program_due(self, program_id: str):
        """Return the time listener that starts a program on schedule."""

        async def _async_due(now: datetime) -> None:
            program = self.programs.get(program_id)
            if program is None:
                return
            if not self.enabled or not self.program_enabled.get(program_id, True):
                return
            if not program.runs_on(dt_util.as_local(now).date()):
                return
            runs = self._program_runs(program, SOURCE_PROGRAM)
            if runs and (self.queue or self.active or self.in_gap):
                # Keep a gap between the previous program and this one.
                runs[0].gap_seconds = program.gap_seconds
            _LOGGER.debug("Program %s is due", program.name)
            await self.async_enqueue(runs)

        return _async_due

    async def async_enqueue(self, runs: list[ZoneRun]) -> None:
        """Add runs to the end of the queue and start if idle."""
        self.queue.extend(runs)
        if self.active is None and not self.in_gap:
            await self._async_start_next()
        else:
            self._notify()

    async def async_stop_all(self) -> None:
        """Turn every zone off and clear the queue."""
        self._cancel_timers()
        self._record_delivered()
        self.queue.clear()
        self.active = None
        self.active_ends = None
        self.active_started = None
        self.in_gap = False
        self.manual_on.clear()
        await self._async_all_off()
        self._notify()

    async def async_stop_zone(self, zone_id: str) -> None:
        """Stop one zone, whether it is running or waiting in the queue."""
        if zone_id not in self.zones:
            raise HomeAssistantError(f"Unknown zone {zone_id}")
        self.queue = deque(run for run in self.queue if run.zone_id != zone_id)
        if self.active is not None and self.active.zone_id == zone_id:
            await self._async_finish_active()
        else:
            self._notify()

    async def async_skip(self) -> None:
        """End the active zone and move on to the next one."""
        if self.active is not None:
            await self._async_finish_active()
        elif self.in_gap:
            self._cancel_gap()
            await self._async_start_next()
        elif self.queue:
            self.queue.popleft()
            self._notify()

    # ------------------------------------------------------------------
    # Engine

    async def _async_start_next(self) -> None:
        """Start the next runnable zone in the queue, or go idle."""
        if self.active is not None or self.manual_on:
            self._notify()
            return

        while self.queue:
            run = self.queue.popleft()
            zone = self.zones.get(run.zone_id)
            if zone is None or not zone.enabled:
                continue
            if run.depth:
                run.seconds = self._depth_seconds(zone, starting_now=True)
                if run.seconds < MIN_DEPTH_RUN_SECONDS:
                    _LOGGER.info(
                        "Skipping zone %s: its weekly goal is already met", zone.name
                    )
                    continue
            if run.seconds <= 0:
                continue
            state = self.hass.states.get(zone.entity_id)
            if state is None or state.state == STATE_UNAVAILABLE:
                _LOGGER.warning(
                    "Skipping zone %s because %s is unavailable",
                    zone.name,
                    zone.entity_id,
                )
                continue

            if not await self._async_switch(zone, True):
                continue

            self.active = run
            self.active_started = dt_util.utcnow()
            self.active_ends = self.active_started + timedelta(seconds=run.seconds)
            self._run_timer = async_call_later(
                self.hass, run.seconds, self._async_run_timer_fired
            )
            self._start_tick()
            self._notify()
            return

        self._stop_tick()
        self._notify()

    async def _async_run_timer_fired(self, _now: datetime) -> None:
        self._run_timer = None
        await self._async_finish_active()

    async def _async_finish_active(self, *, turn_off: bool = True) -> None:
        """End the active run and continue with the queue."""
        self._cancel_run_timer()
        self._record_delivered()
        zone = self.active_zone
        self.active = None
        self.active_ends = None
        self.active_started = None
        if turn_off and zone is not None:
            await self._async_switch(zone, False)

        gap = self.queue[0].gap_seconds if self.queue else 0
        if gap > 0 and not self.manual_on:
            self.in_gap = True
            self._gap_timer = async_call_later(
                self.hass, gap, self._async_gap_timer_fired
            )
            self._notify()
            return
        await self._async_start_next()

    async def _async_gap_timer_fired(self, _now: datetime) -> None:
        self._gap_timer = None
        self.in_gap = False
        await self._async_start_next()

    async def _async_interrupt_active(self) -> None:
        """Stop the active run and put its remaining time back in the queue."""
        self._cancel_gap()
        if self.active is None:
            return
        remaining = self.seconds_remaining or 0
        run = self.active
        zone = self.active_zone
        self._cancel_run_timer()
        self._record_delivered()
        self.active = None
        self.active_ends = None
        self.active_started = None
        if zone is not None:
            await self._async_switch(zone, False)
        if remaining > 1:
            self.queue.appendleft(
                ZoneRun(
                    run.zone_id,
                    remaining,
                    run.source,
                    gap_seconds=0,
                    program_id=run.program_id,
                )
            )

    @callback
    def _async_zone_changed(self, event: Event[EventStateChangedData]) -> None:
        """React to a zone output changing state."""
        new_state = event.data["new_state"]
        old_state = event.data["old_state"]
        if new_state is None:
            return
        if new_state.context.id in self._our_contexts:
            return
        zone = self._by_entity.get(event.data["entity_id"])
        if zone is None:
            return

        was_on = old_state is not None and old_state.state in ON_STATES
        is_on = new_state.state in ON_STATES
        if was_on == is_on:
            return

        self.hass.async_create_task(self._async_handle_hand_change(zone, is_on))

    async def _async_handle_hand_change(self, zone: Zone, is_on: bool) -> None:
        """Apply the manual-always-wins rules for a change made by hand."""
        active_zone = self.active_zone
        if is_on:
            if active_zone is not None and active_zone.id == zone.id:
                return
            self.manual_on.add(zone.entity_id)
            # Pause: hand the water over to the zone switched on by hand.
            await self._async_interrupt_active()
            self._notify()
            return

        if zone.entity_id in self.manual_on:
            self.manual_on.discard(zone.entity_id)
            if not self.manual_on:
                await self._async_start_next()
            else:
                self._notify()
            return

        if active_zone is not None and active_zone.id == zone.id:
            # Someone turned the running zone off: move on to the next one.
            await self._async_finish_active(turn_off=False)

    # ------------------------------------------------------------------
    # Outputs

    async def _async_switch(self, zone: Zone, on: bool) -> bool:
        """Turn a zone output on or off. Return False if the call failed."""
        domain = zone.entity_id.split(".", 1)[0]
        if domain == "valve":
            service = "open_valve" if on else "close_valve"
        elif domain == "switch":
            service = "turn_on" if on else "turn_off"
        else:
            domain = "homeassistant"
            service = "turn_on" if on else "turn_off"

        context = Context()
        self._our_contexts.append(context.id)
        try:
            await self.hass.services.async_call(
                domain,
                service,
                {ATTR_ENTITY_ID: zone.entity_id},
                blocking=True,
                context=context,
            )
        except (HomeAssistantError, ValueError) as err:
            _LOGGER.warning(
                "Could not turn %s zone %s (%s): %s",
                "on" if on else "off",
                zone.name,
                zone.entity_id,
                err,
            )
            return False
        return True

    async def _async_all_off(self) -> None:
        """Turn off every zone output that is on."""
        for zone in self.zones.values():
            state = self.hass.states.get(zone.entity_id)
            if state is not None and state.state in ON_STATES:
                await self._async_switch(zone, False)

    # ------------------------------------------------------------------
    # Timers and updates

    def _cancel_run_timer(self) -> None:
        if self._run_timer is not None:
            self._run_timer()
            self._run_timer = None

    def _cancel_gap(self) -> None:
        if self._gap_timer is not None:
            self._gap_timer()
            self._gap_timer = None
        self.in_gap = False

    def _cancel_timers(self) -> None:
        self._cancel_run_timer()
        self._cancel_gap()
        self._stop_tick()

    def _start_tick(self) -> None:
        if self._tick_unsub is None:
            self._tick_unsub = async_track_time_interval(
                self.hass, self._tick, TICK_INTERVAL
            )

    def _stop_tick(self) -> None:
        if self._tick_unsub is not None:
            self._tick_unsub()
            self._tick_unsub = None

    @callback
    def _tick(self, _now: datetime) -> None:
        self._notify()

    @callback
    def _notify(self) -> None:
        async_dispatcher_send(self.hass, signal_update(self.entry_id))
