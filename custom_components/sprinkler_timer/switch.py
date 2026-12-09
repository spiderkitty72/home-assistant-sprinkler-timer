"""Switches for the Sprinkler Timer integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import STATE_OFF
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import SprinklerConfigEntry
from .entity import SprinklerEntity
from .models import Program


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SprinklerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the controller and program switches."""
    entities: list[SwitchEntity] = [ControllerEnabledSwitch(entry, "enabled")]
    entities.extend(
        ProgramEnabledSwitch(entry, program)
        for program in entry.runtime_data.programs.values()
    )
    async_add_entities(entities)


class ControllerEnabledSwitch(SprinklerEntity, RestoreEntity, SwitchEntity):
    """Master switch. Off stops schedules; manual runs still work."""

    _attr_translation_key = "controller_enabled"

    async def async_added_to_hass(self) -> None:
        """Restore the last state."""
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None:
            self.controller.set_enabled(last.state != STATE_OFF)

    @property
    def is_on(self) -> bool:
        """Return True if schedules are enabled."""
        return self.controller.enabled

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable schedules."""
        self.controller.set_enabled(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable schedules."""
        self.controller.set_enabled(False)


class ProgramEnabledSwitch(SprinklerEntity, RestoreEntity, SwitchEntity):
    """Turn one program's schedule on or off without deleting it."""

    _attr_translation_key = "program_enabled"

    def __init__(self, entry: SprinklerConfigEntry, program: Program) -> None:
        """Initialise the switch."""
        super().__init__(entry, f"program_{program.id}_enabled")
        self.program_id = program.id
        self._attr_translation_placeholders = {"program": program.name}

    async def async_added_to_hass(self) -> None:
        """Restore the last state."""
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None:
            self.controller.set_program_enabled(
                self.program_id, last.state != STATE_OFF
            )

    @property
    def is_on(self) -> bool:
        """Return True if the program's schedule is on."""
        return self.controller.program_enabled.get(self.program_id, True)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the program's schedule."""
        program = self.controller.programs[self.program_id]
        next_start = self.controller.program_next_start(self.program_id)
        zones = self.controller.zones
        return {
            "days": list(program.days),
            "start_time": program.start_time.isoformat(),
            "sequence": [
                {
                    "zone": zones[step.zone_id].name
                    if step.zone_id in zones
                    else step.zone_id,
                    "minutes": step.minutes,
                }
                for step in program.sequence
            ],
            "next_start": next_start.isoformat() if next_start else None,
        }

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable the program."""
        self.controller.set_program_enabled(self.program_id, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable the program."""
        self.controller.set_program_enabled(self.program_id, False)
