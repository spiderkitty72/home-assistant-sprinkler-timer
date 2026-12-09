"""Sensors for the Sprinkler Timer integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import SprinklerConfigEntry
from .const import STATUSES
from .entity import SprinklerEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SprinklerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up controller sensors."""
    async_add_entities(
        [StatusSensor(entry, "status"), TimeRemainingSensor(entry, "time_remaining")]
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
        return {
            "current_zone": zone.name if zone else None,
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
