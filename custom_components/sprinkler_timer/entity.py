"""Base entity for the Sprinkler Timer integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, signal_update
from .controller import SprinklerController


class SprinklerEntity(Entity):
    """An entity that belongs to one controller device."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry: ConfigEntry, key: str) -> None:
        """Initialise the entity."""
        self.controller: SprinklerController = entry.runtime_data
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="Sprinkler Timer",
            model="Controller",
        )

    async def async_added_to_hass(self) -> None:
        """Update when the controller changes."""
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                signal_update(self.controller.entry_id),
                self._handle_update,
            )
        )

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()
