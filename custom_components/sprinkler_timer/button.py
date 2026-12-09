"""Buttons for the Sprinkler Timer integration."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import SprinklerConfigEntry
from .entity import SprinklerEntity
from .models import Zone


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SprinklerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up controller and zone buttons."""
    entities: list[ButtonEntity] = [
        StopAllButton(entry, "stop_all"),
        SkipButton(entry, "skip"),
    ]
    entities.extend(
        ZoneRunButton(entry, zone) for zone in entry.runtime_data.zones.values()
    )
    async_add_entities(entities)


class StopAllButton(SprinklerEntity, ButtonEntity):
    """Turn every zone off and clear the queue."""

    _attr_translation_key = "stop_all"

    async def async_press(self) -> None:
        """Stop everything."""
        await self.controller.async_stop_all()


class SkipButton(SprinklerEntity, ButtonEntity):
    """End the current zone and move to the next."""

    _attr_translation_key = "skip"

    async def async_press(self) -> None:
        """Skip the current zone."""
        await self.controller.async_skip()


class ZoneRunButton(SprinklerEntity, ButtonEntity):
    """Run one zone now for its manual run time."""

    _attr_translation_key = "zone_run"

    def __init__(self, entry: SprinklerConfigEntry, zone: Zone) -> None:
        """Initialise the button."""
        super().__init__(entry, f"zone_{zone.id}_run")
        self.zone_id = zone.id
        self._attr_translation_placeholders = {"zone": zone.name}

    async def async_press(self) -> None:
        """Run the zone."""
        await self.controller.async_run_zone(self.zone_id)
