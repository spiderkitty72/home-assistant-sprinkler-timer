"""Weekly water tracking for depth goal zones.

Keeps, for the current week, how many inches each depth goal zone has put
down and how much rain has fallen. The week starts at midnight on the
controller's week start day. Totals are saved so they survive restarts.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import (
    CALLBACK_TYPE,
    Event,
    EventStateChangedData,
    HomeAssistant,
    State,
    callback,
)
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN, RAIN_DAILY, WEEK_DAYS

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
SAVE_DELAY = 10

MM_PER_INCH = 25.4


def week_start_date(day: date, week_start: str) -> date:
    """Return the first day of the week that contains ``day``."""
    start_weekday = (WEEK_DAYS.index(week_start) - 1) % 7  # Monday is 0
    return day - timedelta(days=(day.weekday() - start_weekday) % 7)


def rain_inches(state: State | None) -> float | None:
    """Read a rain sensor's value in inches, or None if it has none."""
    if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
        return None
    try:
        value = float(state.state)
    except ValueError:
        return None
    unit = (state.attributes.get("unit_of_measurement") or "in").lower()
    if unit == "mm":
        return value / MM_PER_INCH
    if unit == "cm":
        return value * 10 / MM_PER_INCH
    return value


class WaterTracker:
    """Track water delivered and rain fallen this week."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry_id: str,
        week_start: str,
        rain_sensor: str | None,
        rain_sensor_type: str,
    ) -> None:
        """Initialise the tracker."""
        self.hass = hass
        self.week_start = week_start
        self.rain_sensor = rain_sensor
        self.rain_sensor_type = rain_sensor_type
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}"
        )
        self._week: date | None = None
        self._delivered: dict[str, float] = {}
        self._daily_rain: dict[str, float] = {}
        self._unsub: CALLBACK_TYPE | None = None

    async def async_load(self) -> None:
        """Load saved totals and start following the rain sensor."""
        data = await self._store.async_load() or {}
        if week := data.get("week"):
            self._week = date.fromisoformat(week)
        self._delivered = {k: float(v) for k, v in data.get("delivered", {}).items()}
        self._daily_rain = {k: float(v) for k, v in data.get("daily_rain", {}).items()}
        self._roll_week()

        if self.rain_sensor and self.rain_sensor_type == RAIN_DAILY:
            self._record_daily(self.hass.states.get(self.rain_sensor))
            self._unsub = async_track_state_change_event(
                self.hass, [self.rain_sensor], self._rain_changed
            )

    async def async_unload(self) -> None:
        """Stop following the rain sensor and save."""
        if self._unsub is not None:
            self._unsub()
            self._unsub = None
        await self._store.async_save(self._data())

    async def async_remove(self) -> None:
        """Delete saved totals."""
        await self._store.async_remove()

    # ------------------------------------------------------------------

    def current_week_start(self) -> datetime:
        """Return midnight at the start of this week, local time."""
        start = week_start_date(dt_util.now().date(), self.week_start)
        return dt_util.start_of_local_day(start)

    def next_week_start(self) -> datetime:
        """Return midnight at the start of next week, local time."""
        start = week_start_date(dt_util.now().date(), self.week_start)
        return dt_util.start_of_local_day(start + timedelta(days=7))

    def delivered(self, zone_id: str) -> float:
        """Return inches a zone has put down this week."""
        self._roll_week()
        return self._delivered.get(zone_id, 0.0)

    def add_delivered(self, zone_id: str, inches: float) -> None:
        """Record water a zone put down."""
        if inches <= 0:
            return
        self._roll_week()
        self._delivered[zone_id] = self._delivered.get(zone_id, 0.0) + inches
        self._save()

    @property
    def rain_this_week(self) -> float:
        """Return inches of rain this week, from the rain sensor."""
        if not self.rain_sensor:
            return 0.0
        self._roll_week()
        if self.rain_sensor_type == RAIN_DAILY:
            self._record_daily(self.hass.states.get(self.rain_sensor))
            return sum(self._daily_rain.values())
        return rain_inches(self.hass.states.get(self.rain_sensor)) or 0.0

    # ------------------------------------------------------------------

    def _roll_week(self) -> None:
        """Start fresh totals when a new week begins."""
        week = week_start_date(dt_util.now().date(), self.week_start)
        if self._week != week:
            if self._week is not None:
                _LOGGER.debug("New watering week starting %s", week)
            self._week = week
            self._delivered = {}
            self._daily_rain = {
                day: value
                for day, value in self._daily_rain.items()
                if date.fromisoformat(day) >= week
            }
            self._save()

    def _record_daily(self, state: State | None) -> None:
        """Keep the highest reading of a daily rain sensor for each day.

        A daily sensor counts up through the day and resets at midnight, so
        its highest value is that day's total.
        """
        value = rain_inches(state)
        if value is None or state is None:
            return
        # File the reading under the day the sensor reported it, so a value
        # from before a midnight reset is not counted for the new day.
        day = dt_util.as_local(state.last_updated).date()
        if day < week_start_date(dt_util.now().date(), self.week_start):
            return
        key = day.isoformat()
        if value > self._daily_rain.get(key, 0.0):
            self._daily_rain[key] = value
            self._save()

    @callback
    def _rain_changed(self, event: Event[EventStateChangedData]) -> None:
        self._roll_week()
        self._record_daily(event.data["new_state"])

    def _save(self) -> None:
        self._store.async_delay_save(self._data, SAVE_DELAY)

    @callback
    def _data(self) -> dict[str, Any]:
        return {
            "week": self._week.isoformat() if self._week else None,
            "delivered": self._delivered,
            "daily_rain": self._daily_rain,
        }
