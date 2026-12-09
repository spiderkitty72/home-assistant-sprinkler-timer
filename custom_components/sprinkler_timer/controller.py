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
"""

from __future__ import annotations

import logging
from collections import deque
from collections.abc import Callable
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
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util

from .const import (
    SOURCE_MANUAL,
    STATUS_IDLE,
    STATUS_PAUSED,
    STATUS_RUNNING,
    signal_update,
)
from .models import Zone, ZoneRun

_LOGGER = logging.getLogger(__name__)

ON_STATES = {"on", "open", "opening"}
TICK_INTERVAL = timedelta(seconds=10)
# Remember this many of our own service call contexts so that the state
# changes they cause are not mistaken for someone switching a zone by hand.
CONTEXT_HISTORY = 50


class SprinklerController:
    """Queue and run zones for one controller, one at a time."""

    def __init__(self, hass: HomeAssistant, entry_id: str, zones: list[Zone]) -> None:
        """Initialise the controller."""
        self.hass = hass
        self.entry_id = entry_id
        self.zones: dict[str, Zone] = {zone.id: zone for zone in zones}
        self._by_entity: dict[str, Zone] = {zone.entity_id: zone for zone in zones}

        self.queue: deque[ZoneRun] = deque()
        self.active: ZoneRun | None = None
        self.active_ends: datetime | None = None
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
        if self._by_entity:
            self._unsubs.append(
                async_track_state_change_event(
                    self.hass, list(self._by_entity), self._async_zone_changed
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
        self.queue.clear()
        self.active = None
        self.active_ends = None
        self.in_gap = False
        await self._async_all_off()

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
        self.queue.clear()
        self.active = None
        self.active_ends = None
        self.in_gap = False
        self.manual_on.clear()
        await self._async_all_off()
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
            self.active_ends = dt_util.utcnow() + timedelta(seconds=run.seconds)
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
        zone = self.active_zone
        self.active = None
        self.active_ends = None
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
        self.active = None
        self.active_ends = None
        if zone is not None:
            await self._async_switch(zone, False)
        if remaining > 1:
            self.queue.appendleft(
                ZoneRun(run.zone_id, remaining, run.source, gap_seconds=0)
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
