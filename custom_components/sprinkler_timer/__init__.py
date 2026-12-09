"""The Sprinkler Timer integration.

Each config entry is one independent controller with its own zones,
programs and settings.
"""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import CONF_ZONES, DOMAIN
from .controller import SprinklerController
from .models import Zone

PLATFORMS: list[Platform] = [Platform.BUTTON, Platform.SENSOR]

type SprinklerConfigEntry = ConfigEntry[SprinklerController]


async def async_setup_entry(hass: HomeAssistant, entry: SprinklerConfigEntry) -> bool:
    """Set up a sprinkler controller from a config entry."""
    zones = [Zone.from_dict(data) for data in entry.options.get(CONF_ZONES, [])]
    _remove_stale_zone_entities(hass, entry, zones)

    controller = SprinklerController(hass, entry.entry_id, zones)
    entry.runtime_data = controller
    await controller.async_start()

    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: SprinklerConfigEntry) -> bool:
    """Unload a sprinkler controller and turn its zones off."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_shutdown()
    return unloaded


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload the controller when its options change."""
    await hass.config_entries.async_reload(entry.entry_id)


def _remove_stale_zone_entities(
    hass: HomeAssistant, entry: ConfigEntry, zones: list[Zone]
) -> None:
    """Remove entities that belong to zones which were deleted."""
    registry = er.async_get(hass)
    prefix = f"{entry.entry_id}_zone_"
    keep = {zone.id for zone in zones}
    for reg_entry in er.async_entries_for_config_entry(registry, entry.entry_id):
        unique_id = reg_entry.unique_id
        if not unique_id.startswith(prefix):
            continue
        zone_id = unique_id[len(prefix) :].split("_", 1)[0]
        if zone_id not in keep:
            registry.async_remove(reg_entry.entity_id)


__all__ = ["DOMAIN", "SprinklerConfigEntry"]
