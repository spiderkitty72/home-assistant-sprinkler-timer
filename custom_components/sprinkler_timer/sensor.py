"""Sensors for the Sprinkler Timer integration."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import UnitOfPrecipitationDepth, UnitOfTime
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_time_change

from . import SprinklerConfigEntry
from .const import STATUSES
from .entity import SprinklerEntity
from .models import Zone


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SprinklerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up controller sensors."""
    async_add_entities(
        [
            StatusSensor(entry, "status"),
            TimeRemainingSensor(entry, "time_remaining"),
            NextRunSensor(entry, "next_run"),
        ]
    )
    controller = entry.runtime_data
    if controller.water is not None and controller.water.rain_sensor:
        async_add_entities([RainThisWeekSensor(entry, "rain_this_week")])
    async_add_entities(
        ZoneWaterSensor(entry, zone)
        for zone in controller.zones.values()
        if zone.uses_depth
    )


class StatusSensor(SprinklerEntity, SensorEntity):
    """Idle, running or paused, with the current zone as attributes."""

    _attr_translation_key = "status"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = STATUSES

    @property
    def native_value(self) -> str:
        """Return the controller status."""
        return self.controller.status

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the current zone and the queue."""
        controller = self.controller
        zone = controller.active_zone
        program = controller.active_program
        return {
            "current_zone": zone.name if zone else None,
            "current_program": program.name if program else None,
            "source": controller.active.source if controller.active else None,
            "queue": controller.queued_zone_names,
        }


class TimeRemainingSensor(SprinklerEntity, SensorEntity):
    """Minutes left on the running zone."""

    _attr_translation_key = "time_remaining"
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_suggested_display_precision = 1

    @property
    def native_value(self) -> float | None:
        """Return minutes left, or None when no zone is running."""
        seconds = self.controller.seconds_remaining
        if seconds is None:
            return None
        return round(seconds / 60, 2)


class NextRunSensor(SprinklerEntity, SensorEntity):
    """When the next scheduled program starts."""

    _attr_translation_key = "next_run"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    async def async_added_to_hass(self) -> None:
        """Also refresh at each minute, so a passed start moves on."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_track_time_change(self.hass, self._handle_minute, second=0)
        )

    @callback
    def _handle_minute(self, _now: datetime) -> None:
        self.async_write_ha_state()

    @property
    def native_value(self) -> datetime | None:
        """Return the next start time."""
        return self.controller.next_run

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the name of the next program."""
        controller = self.controller
        next_run = controller.next_run
        name = None
        if next_run is not None:
            name = next(
                (
                    controller.programs[pid].name
                    for pid in controller.programs
                    if controller.program_next_start(pid) == next_run
                ),
                None,
            )
        return {"program": name}


class _MinuteRefresh(SprinklerEntity):
    """Also refresh once a minute, for values that change with time."""

    async def async_added_to_hass(self) -> None:
        """Start the minute refresh."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_track_time_change(self.hass, self._handle_minute, second=0)
        )

    @callback
    def _handle_minute(self, _now: datetime) -> None:
        self.async_write_ha_state()


class RainThisWeekSensor(_MinuteRefresh, SensorEntity):
    """Inches of rain so far this week, from the rain sensor."""

    _attr_translation_key = "rain_this_week"
    _attr_device_class = SensorDeviceClass.PRECIPITATION
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfPrecipitationDepth.INCHES
    _attr_suggested_display_precision = 2

    @property
    def native_value(self) -> float:
        """Return this week's rain."""
        return round(self.controller.water.rain_this_week, 3)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return when the week started."""
        return {"week_start": self.controller.water.current_week_start().isoformat()}


class ZoneWaterSensor(_MinuteRefresh, SensorEntity):
    """Water a depth goal zone has put down this week, and its plan."""

    _attr_translation_key = "zone_water"
    _attr_device_class = SensorDeviceClass.PRECIPITATION
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfPrecipitationDepth.INCHES
    _attr_suggested_display_precision = 2

    def __init__(self, entry: SprinklerConfigEntry, zone: Zone) -> None:
        """Initialise the sensor."""
        super().__init__(entry, f"zone_{zone.id}_water")
        self.zone = zone
        self._attr_translation_placeholders = {"zone": zone.name}

    @property
    def native_value(self) -> float:
        """Return inches delivered this week."""
        return round(self.controller.water.delivered(self.zone.id), 3)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the weekly goal and the plan for the remaining runs."""
        plan = self.controller.depth_plan(self.zone)
        if plan is None:
            return {}

        def _r(value: float | None, digits: int = 3) -> float | None:
            return None if value is None else round(value, digits)

        return {
            "weekly_goal": plan.goal,
            "rain_this_week": _r(plan.rain),
            "still_needed": _r(plan.needed),
            "runs_left": plan.runs_left,
            "inches_per_run": _r(plan.inches_per_run),
            "minutes_per_run": _r(plan.minutes_per_run, 1),
            "goal_capped": plan.capped,
        }
