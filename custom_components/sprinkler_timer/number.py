"""Program multipliers for the Sprinkler Timer integration."""

from __future__ import annotations

from homeassistant.components.number import NumberMode, RestoreNumber
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import SprinklerConfigEntry
from .const import DEFAULT_MULTIPLIER, MAX_MULTIPLIER, MIN_MULTIPLIER
from .entity import SprinklerEntity
from .models import Program


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SprinklerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up a multiplier for each program."""
    async_add_entities(
        ProgramMultiplier(entry, program)
        for program in entry.runtime_data.programs.values()
    )


class ProgramMultiplier(SprinklerEntity, RestoreNumber):
    """Scale the run time of a program's basic zones."""

    _attr_translation_key = "program_multiplier"
    _attr_native_min_value = MIN_MULTIPLIER
    _attr_native_max_value = MAX_MULTIPLIER
    _attr_native_step = 0.1
    _attr_native_unit_of_measurement = "x"
    _attr_mode = NumberMode.SLIDER

    def __init__(self, entry: SprinklerConfigEntry, program: Program) -> None:
        """Initialise the number."""
        super().__init__(entry, f"program_{program.id}_multiplier")
        self.program_id = program.id
        self._attr_translation_placeholders = {"program": program.name}

    async def async_added_to_hass(self) -> None:
        """Restore the last value."""
        await super().async_added_to_hass()
        last = await self.async_get_last_number_data()
        if last is not None and last.native_value is not None:
            value = min(MAX_MULTIPLIER, max(MIN_MULTIPLIER, last.native_value))
            self.controller.set_multiplier(self.program_id, value)

    @property
    def native_value(self) -> float:
        """Return the multiplier."""
        return self.controller.multipliers.get(self.program_id, DEFAULT_MULTIPLIER)

    async def async_set_native_value(self, value: float) -> None:
        """Change the multiplier."""
        self.controller.set_multiplier(self.program_id, round(value, 2))
