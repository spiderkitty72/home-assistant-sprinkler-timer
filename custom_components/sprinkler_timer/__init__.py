"""The Sprinkler Timer integration.

Each config entry is one independent controller with its own zones,
programs and settings.
"""

from __future__ import annotations

from pathlib import Path

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .const import (
    CONF_PROGRAMS,
    CONF_RAIN_SENSOR,
    CONF_RAIN_SENSOR_TYPE,
    CONF_WEEK_START,
    CONF_ZONES,
    DEFAULT_WEEK_START,
    DOMAIN,
    RAIN_WEEKLY,
)
from .controller import SprinklerController
from .models import Program, Zone
from .water import WaterTracker
from .websocket import async_register_websocket

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
CARDS_URL = f"/{DOMAIN}/sprinkler-timer-cards.js"
CARDS_FILE = Path(__file__).parent / "frontend" / "sprinkler-timer-cards.js"

PLATFORMS: list[Platform] = [
    Platform.BUTTON,
    Platform.NUMBER,
    Platform.SENSOR,
    Platform.SWITCH,
]

type SprinklerConfigEntry = ConfigEntry[SprinklerController]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the dashboard cards and their websocket commands."""
    async_register_websocket(hass)
    if hass.http is not None and "frontend" in hass.config.components:
        from homeassistant.components.frontend import add_extra_js_url
        from homeassistant.components.http import StaticPathConfig

        integration = await async_get_integration(hass, DOMAIN)
        await hass.http.async_register_static_paths(
            [StaticPathConfig(CARDS_URL, str(CARDS_FILE), cache_headers=False)]
        )
        add_extra_js_url(hass, f"{CARDS_URL}?v={integration.version}")
    return True


async def async_setup_entry(hass: HomeAssistant, entry: SprinklerConfigEntry) -> bool:
    """Set up a sprinkler controller from a config entry."""
    zones = [Zone.from_dict(data) for data in entry.options.get(CONF_ZONES, [])]
    programs = [
        Program.from_dict(data) for data in entry.options.get(CONF_PROGRAMS, [])
    ]
    _remove_stale_entities(hass, entry, "zone", {zone.id for zone in zones})
    _remove_stale_entities(hass, entry, "program", {p.id for p in programs})

    water = WaterTracker(
        hass,
        entry.entry_id,
        entry.options.get(CONF_WEEK_START, DEFAULT_WEEK_START),
        entry.options.get(CONF_RAIN_SENSOR) or None,
        entry.options.get(CONF_RAIN_SENSOR_TYPE, RAIN_WEEKLY),
    )
    controller = SprinklerController(hass, entry.entry_id, zones, programs, water)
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


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Delete the controller's saved water totals."""
    await WaterTracker(
        hass, entry.entry_id, DEFAULT_WEEK_START, None, ""
    ).async_remove()


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload the controller when its options change."""
    await hass.config_entries.async_reload(entry.entry_id)


def _remove_stale_entities(
    hass: HomeAssistant, entry: ConfigEntry, kind: str, keep: set[str]
) -> None:
    """Remove entities that belong to zones or programs which were deleted."""
    registry = er.async_get(hass)
    prefix = f"{entry.entry_id}_{kind}_"
    for reg_entry in er.async_entries_for_config_entry(registry, entry.entry_id):
        unique_id = reg_entry.unique_id
        if not unique_id.startswith(prefix):
            continue
        item_id = unique_id[len(prefix) :].split("_", 1)[0]
        if item_id not in keep:
            registry.async_remove(reg_entry.entity_id)


__all__ = ["DOMAIN", "SprinklerConfigEntry"]
