"""Config flow for the Sprinkler Timer integration."""

from __future__ import annotations

import uuid
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TimeSelector,
)

from .const import (
    CONF_PROGRAM_DAYS,
    CONF_PROGRAM_GAP,
    CONF_PROGRAM_ID,
    CONF_PROGRAM_NAME,
    CONF_PROGRAM_SEQUENCE,
    CONF_PROGRAM_START,
    CONF_PROGRAMS,
    CONF_RAIN_SENSOR,
    CONF_RAIN_SENSOR_TYPE,
    CONF_STEP_MINUTES,
    CONF_STEP_ZONE,
    CONF_WEEK_START,
    CONF_ZONE_DEPTH_GOAL,
    CONF_ZONE_ENABLED,
    CONF_ZONE_ENTITY,
    CONF_ZONE_GOAL_RAISES_MAX,
    CONF_ZONE_HARD_LIMIT,
    CONF_ZONE_ID,
    CONF_ZONE_MANUAL_MINUTES,
    CONF_ZONE_MAX_RUN,
    CONF_ZONE_NAME,
    CONF_ZONE_RATE,
    CONF_ZONE_RATE_UNIT,
    CONF_ZONE_WEEKLY_GOAL,
    CONF_ZONES,
    DEFAULT_GAP_SECONDS,
    DEFAULT_HARD_LIMIT_MINUTES,
    DEFAULT_MANUAL_MINUTES,
    DEFAULT_MAX_RUN_MINUTES,
    DEFAULT_WEEK_START,
    DOMAIN,
    RAIN_SENSOR_TYPES,
    RAIN_WEEKLY,
    RATE_IN_PER_HOUR,
    RATE_UNITS,
    WEEK_DAYS,
)

WEEK_START_SELECTOR = SelectSelector(
    SelectSelectorConfig(
        options=WEEK_DAYS,
        mode=SelectSelectorMode.DROPDOWN,
        translation_key=CONF_WEEK_START,
    )
)

CONF_ZONE = "zone"
CONF_PROGRAM = "program"
CONF_PROGRAM_ZONES = "zones"

DAYS_SELECTOR = SelectSelector(
    SelectSelectorConfig(
        options=WEEK_DAYS,
        multiple=True,
        mode=SelectSelectorMode.LIST,
        translation_key=CONF_PROGRAM_DAYS,
    )
)


def _minutes_selector(maximum: int) -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(
            min=1,
            max=maximum,
            step=1,
            mode=NumberSelectorMode.BOX,
            unit_of_measurement="min",
        )
    )


def _zone_schema(zone: dict[str, Any]) -> vol.Schema:
    """Build the add or edit zone form, pre-filled with ``zone``."""
    return vol.Schema(
        {
            vol.Required(
                CONF_ZONE_NAME, default=zone.get(CONF_ZONE_NAME, vol.UNDEFINED)
            ): TextSelector(),
            vol.Required(
                CONF_ZONE_ENTITY, default=zone.get(CONF_ZONE_ENTITY, vol.UNDEFINED)
            ): EntitySelector(EntitySelectorConfig(domain=["switch", "valve"])),
            vol.Required(
                CONF_ZONE_MANUAL_MINUTES,
                default=zone.get(CONF_ZONE_MANUAL_MINUTES, DEFAULT_MANUAL_MINUTES),
            ): _minutes_selector(1440),
            vol.Required(
                CONF_ZONE_MAX_RUN,
                default=zone.get(CONF_ZONE_MAX_RUN, DEFAULT_MAX_RUN_MINUTES),
            ): _minutes_selector(1440),
            vol.Required(
                CONF_ZONE_HARD_LIMIT,
                default=zone.get(CONF_ZONE_HARD_LIMIT, DEFAULT_HARD_LIMIT_MINUTES),
            ): _minutes_selector(1440),
            vol.Required(
                CONF_ZONE_ENABLED, default=zone.get(CONF_ZONE_ENABLED, True)
            ): BooleanSelector(),
            vol.Required(
                CONF_ZONE_DEPTH_GOAL, default=zone.get(CONF_ZONE_DEPTH_GOAL, False)
            ): BooleanSelector(),
            vol.Required(
                CONF_ZONE_WEEKLY_GOAL, default=zone.get(CONF_ZONE_WEEKLY_GOAL, 1.0)
            ): NumberSelector(
                NumberSelectorConfig(
                    min=0,
                    max=10,
                    step=0.05,
                    mode=NumberSelectorMode.BOX,
                    unit_of_measurement="in",
                )
            ),
            vol.Required(
                CONF_ZONE_RATE, default=zone.get(CONF_ZONE_RATE, 1.0)
            ): NumberSelector(
                NumberSelectorConfig(
                    min=0, max=60, step=0.001, mode=NumberSelectorMode.BOX
                )
            ),
            vol.Required(
                CONF_ZONE_RATE_UNIT,
                default=zone.get(CONF_ZONE_RATE_UNIT, RATE_IN_PER_HOUR),
            ): SelectSelector(
                SelectSelectorConfig(
                    options=RATE_UNITS,
                    mode=SelectSelectorMode.LIST,
                    translation_key=CONF_ZONE_RATE_UNIT,
                )
            ),
            vol.Required(
                CONF_ZONE_GOAL_RAISES_MAX,
                default=zone.get(CONF_ZONE_GOAL_RAISES_MAX, False),
            ): BooleanSelector(),
        }
    )


class SprinklerTimerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Create a new sprinkler controller. Many controllers are allowed."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the controller name and week start day."""
        errors: dict[str, str] = {}
        if user_input is not None:
            name = user_input[CONF_NAME].strip()
            if not name:
                errors[CONF_NAME] = "name_required"
            elif any(
                entry.title.casefold() == name.casefold()
                for entry in self._async_current_entries()
            ):
                errors[CONF_NAME] = "name_exists"
            else:
                return self.async_create_entry(
                    title=name,
                    data={},
                    options={
                        CONF_WEEK_START: user_input[CONF_WEEK_START],
                        CONF_ZONES: [],
                        CONF_PROGRAMS: [],
                    },
                )

        schema = vol.Schema(
            {
                vol.Required(CONF_NAME): str,
                vol.Required(CONF_WEEK_START, default=DEFAULT_WEEK_START): (
                    WEEK_START_SELECTOR
                ),
            }
        )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return SprinklerTimerOptionsFlow()


class SprinklerTimerOptionsFlow(OptionsFlow):
    """Controller settings and zones."""

    def __init__(self) -> None:
        """Initialise the options flow."""
        self._editing_id: str | None = None
        self._program: dict[str, Any] = {}

    @property
    def _zones(self) -> list[dict[str, Any]]:
        return list(self.config_entry.options.get(CONF_ZONES, []))

    @property
    def _programs(self) -> list[dict[str, Any]]:
        return list(self.config_entry.options.get(CONF_PROGRAMS, []))

    def _save(self, **changes: Any) -> ConfigFlowResult:
        return self.async_create_entry(data={**self.config_entry.options, **changes})

    def _zone_choices(self) -> list[SelectOptionDict]:
        return [
            SelectOptionDict(value=zone[CONF_ZONE_ID], label=zone[CONF_ZONE_NAME])
            for zone in self._zones
        ]

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the main menu."""
        menu = ["settings", "add_zone"]
        if self._zones:
            menu += ["edit_zone", "remove_zone", "add_program"]
        if self._programs:
            menu += ["edit_program", "remove_program"]
        return self.async_show_menu(step_id="init", menu_options=menu)

    async def async_step_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit the controller settings."""
        options = self.config_entry.options
        if user_input is not None:
            return self._save(
                **{
                    CONF_WEEK_START: user_input[CONF_WEEK_START],
                    CONF_RAIN_SENSOR: user_input.get(CONF_RAIN_SENSOR),
                    CONF_RAIN_SENSOR_TYPE: user_input[CONF_RAIN_SENSOR_TYPE],
                }
            )

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_WEEK_START,
                    default=options.get(CONF_WEEK_START, DEFAULT_WEEK_START),
                ): WEEK_START_SELECTOR,
                vol.Optional(CONF_RAIN_SENSOR): EntitySelector(
                    EntitySelectorConfig(domain="sensor")
                ),
                vol.Required(
                    CONF_RAIN_SENSOR_TYPE,
                    default=options.get(CONF_RAIN_SENSOR_TYPE, RAIN_WEEKLY),
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=RAIN_SENSOR_TYPES,
                        mode=SelectSelectorMode.LIST,
                        translation_key=CONF_RAIN_SENSOR_TYPE,
                    )
                ),
            }
        )
        return self.async_show_form(
            step_id="settings",
            data_schema=self.add_suggested_values_to_schema(
                schema, {CONF_RAIN_SENSOR: options.get(CONF_RAIN_SENSOR)}
            ),
        )

    async def async_step_add_zone(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Add a zone."""
        self._editing_id = None
        return await self._async_zone_form("add_zone", user_input, {})

    async def async_step_edit_zone(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pick a zone to edit."""
        if user_input is not None:
            self._editing_id = user_input[CONF_ZONE]
            return await self.async_step_zone()

        schema = vol.Schema(
            {
                vol.Required(CONF_ZONE): SelectSelector(
                    SelectSelectorConfig(options=self._zone_choices())
                )
            }
        )
        return self.async_show_form(step_id="edit_zone", data_schema=schema)

    async def async_step_zone(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit the chosen zone."""
        current = next(
            (z for z in self._zones if z[CONF_ZONE_ID] == self._editing_id), {}
        )
        return await self._async_zone_form("zone", user_input, current)

    async def _async_zone_form(
        self,
        step_id: str,
        user_input: dict[str, Any] | None,
        current: dict[str, Any],
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            name = user_input[CONF_ZONE_NAME].strip()
            others = [z for z in self._zones if z[CONF_ZONE_ID] != self._editing_id]
            if not name:
                errors[CONF_ZONE_NAME] = "name_required"
            elif any(z[CONF_ZONE_NAME].casefold() == name.casefold() for z in others):
                errors[CONF_ZONE_NAME] = "zone_name_exists"
            elif any(
                z[CONF_ZONE_ENTITY] == user_input[CONF_ZONE_ENTITY] for z in others
            ):
                errors[CONF_ZONE_ENTITY] = "entity_in_use"
            elif user_input[CONF_ZONE_HARD_LIMIT] < user_input[CONF_ZONE_MAX_RUN]:
                errors[CONF_ZONE_HARD_LIMIT] = "hard_limit_below_max"
            elif user_input[CONF_ZONE_DEPTH_GOAL] and user_input[CONF_ZONE_RATE] <= 0:
                errors[CONF_ZONE_RATE] = "rate_required"
            elif (
                user_input[CONF_ZONE_DEPTH_GOAL]
                and user_input[CONF_ZONE_WEEKLY_GOAL] <= 0
            ):
                errors[CONF_ZONE_WEEKLY_GOAL] = "goal_required"
            else:
                zone = {
                    CONF_ZONE_ID: self._editing_id or uuid.uuid4().hex,
                    CONF_ZONE_NAME: name,
                    CONF_ZONE_ENTITY: user_input[CONF_ZONE_ENTITY],
                    CONF_ZONE_MANUAL_MINUTES: user_input[CONF_ZONE_MANUAL_MINUTES],
                    CONF_ZONE_MAX_RUN: user_input[CONF_ZONE_MAX_RUN],
                    CONF_ZONE_HARD_LIMIT: user_input[CONF_ZONE_HARD_LIMIT],
                    CONF_ZONE_ENABLED: user_input[CONF_ZONE_ENABLED],
                    CONF_ZONE_DEPTH_GOAL: user_input[CONF_ZONE_DEPTH_GOAL],
                    CONF_ZONE_WEEKLY_GOAL: user_input[CONF_ZONE_WEEKLY_GOAL],
                    CONF_ZONE_RATE: user_input[CONF_ZONE_RATE],
                    CONF_ZONE_RATE_UNIT: user_input[CONF_ZONE_RATE_UNIT],
                    CONF_ZONE_GOAL_RAISES_MAX: user_input[CONF_ZONE_GOAL_RAISES_MAX],
                }
                if self._editing_id is None:
                    zones = [*self._zones, zone]
                else:
                    zones = [
                        zone if z[CONF_ZONE_ID] == self._editing_id else z
                        for z in self._zones
                    ]
                return self._save(**{CONF_ZONES: zones})
            current = {**current, **user_input}

        return self.async_show_form(
            step_id=step_id, data_schema=_zone_schema(current), errors=errors
        )

    async def async_step_remove_zone(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Remove one or more zones."""
        if user_input is not None:
            remove = set(user_input[CONF_ZONES])
            zones = [z for z in self._zones if z[CONF_ZONE_ID] not in remove]
            programs = [
                {
                    **p,
                    CONF_PROGRAM_SEQUENCE: [
                        step
                        for step in p.get(CONF_PROGRAM_SEQUENCE, [])
                        if step[CONF_STEP_ZONE] not in remove
                    ],
                }
                for p in self._programs
            ]
            return self._save(**{CONF_ZONES: zones, CONF_PROGRAMS: programs})

        schema = vol.Schema(
            {
                vol.Required(CONF_ZONES): SelectSelector(
                    SelectSelectorConfig(
                        options=self._zone_choices(),
                        multiple=True,
                        mode=SelectSelectorMode.LIST,
                    )
                )
            }
        )
        return self.async_show_form(step_id="remove_zone", data_schema=schema)

    # ------------------------------------------------------------------
    # Programs

    def _program_choices(self) -> list[SelectOptionDict]:
        return [
            SelectOptionDict(value=p[CONF_PROGRAM_ID], label=p[CONF_PROGRAM_NAME])
            for p in self._programs
        ]

    async def async_step_add_program(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Start adding a program."""
        self._editing_id = None
        self._program = {}
        return await self.async_step_program()

    async def async_step_edit_program(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pick a program to edit."""
        if user_input is not None:
            self._editing_id = user_input[CONF_PROGRAM]
            self._program = next(
                p for p in self._programs if p[CONF_PROGRAM_ID] == self._editing_id
            )
            return await self.async_step_program()

        schema = vol.Schema(
            {
                vol.Required(CONF_PROGRAM): SelectSelector(
                    SelectSelectorConfig(options=self._program_choices())
                )
            }
        )
        return self.async_show_form(step_id="edit_program", data_schema=schema)

    async def async_step_program(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Name, days, start time, gap and which zones run, in order."""
        errors: dict[str, str] = {}
        current = self._program
        if user_input is not None:
            name = user_input[CONF_PROGRAM_NAME].strip()
            others = [
                p for p in self._programs if p[CONF_PROGRAM_ID] != self._editing_id
            ]
            if not name:
                errors[CONF_PROGRAM_NAME] = "name_required"
            elif any(
                p[CONF_PROGRAM_NAME].casefold() == name.casefold() for p in others
            ):
                errors[CONF_PROGRAM_NAME] = "program_name_exists"
            elif not user_input[CONF_PROGRAM_DAYS]:
                errors[CONF_PROGRAM_DAYS] = "days_required"
            elif not user_input[CONF_PROGRAM_ZONES]:
                errors[CONF_PROGRAM_ZONES] = "zones_required"
            else:
                self._program = {
                    **current,
                    CONF_PROGRAM_NAME: name,
                    CONF_PROGRAM_DAYS: [
                        d for d in WEEK_DAYS if d in user_input[CONF_PROGRAM_DAYS]
                    ],
                    CONF_PROGRAM_START: user_input[CONF_PROGRAM_START],
                    CONF_PROGRAM_GAP: user_input[CONF_PROGRAM_GAP],
                    CONF_PROGRAM_ZONES: list(user_input[CONF_PROGRAM_ZONES]),
                }
                return await self.async_step_program_minutes()
            current = {**current, **user_input}

        current_zones = current.get(CONF_PROGRAM_ZONES) or [
            step[CONF_STEP_ZONE] for step in current.get(CONF_PROGRAM_SEQUENCE, [])
        ]
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_PROGRAM_NAME,
                    default=current.get(CONF_PROGRAM_NAME, vol.UNDEFINED),
                ): TextSelector(),
                vol.Required(
                    CONF_PROGRAM_DAYS, default=current.get(CONF_PROGRAM_DAYS, [])
                ): DAYS_SELECTOR,
                vol.Required(
                    CONF_PROGRAM_START,
                    default=current.get(CONF_PROGRAM_START, "05:00:00"),
                ): TimeSelector(),
                vol.Required(CONF_PROGRAM_ZONES, default=current_zones): SelectSelector(
                    SelectSelectorConfig(
                        options=self._zone_choices(),
                        multiple=True,
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Required(
                    CONF_PROGRAM_GAP,
                    default=current.get(CONF_PROGRAM_GAP, DEFAULT_GAP_SECONDS),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=0,
                        max=600,
                        step=1,
                        mode=NumberSelectorMode.BOX,
                        unit_of_measurement="s",
                    )
                ),
            }
        )
        return self.async_show_form(
            step_id="program", data_schema=schema, errors=errors
        )

    async def async_step_program_minutes(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Set the minutes for each zone in the program."""
        zones_by_id = {z[CONF_ZONE_ID]: z for z in self._zones}
        order = [z for z in self._program[CONF_PROGRAM_ZONES] if z in zones_by_id]
        # Fields are keyed by zone name so the form shows readable labels.
        names = {zone_id: zones_by_id[zone_id][CONF_ZONE_NAME] for zone_id in order}
        # Depth goal zones have their minutes calculated, so they get no field.
        basic = [
            zone_id
            for zone_id in order
            if not zones_by_id[zone_id].get(CONF_ZONE_DEPTH_GOAL)
        ]
        if not basic and user_input is None:
            user_input = {}

        if user_input is not None:
            program = {
                key: value
                for key, value in self._program.items()
                if key != CONF_PROGRAM_ZONES
            }
            program[CONF_PROGRAM_ID] = self._editing_id or uuid.uuid4().hex
            program[CONF_PROGRAM_SEQUENCE] = [
                {
                    CONF_STEP_ZONE: zone_id,
                    CONF_STEP_MINUTES: user_input.get(names[zone_id], 0),
                }
                for zone_id in order
            ]
            if self._editing_id is None:
                programs = [*self._programs, program]
            else:
                programs = [
                    program if p[CONF_PROGRAM_ID] == self._editing_id else p
                    for p in self._programs
                ]
            return self._save(**{CONF_PROGRAMS: programs})

        existing = {
            step[CONF_STEP_ZONE]: step[CONF_STEP_MINUTES]
            for step in self._program.get(CONF_PROGRAM_SEQUENCE, [])
        }
        schema = vol.Schema(
            {
                vol.Required(
                    names[zone_id],
                    default=existing.get(
                        zone_id,
                        zones_by_id[zone_id].get(
                            CONF_ZONE_MANUAL_MINUTES, DEFAULT_MANUAL_MINUTES
                        ),
                    ),
                ): _minutes_selector(1440)
                for zone_id in basic
            }
        )
        return self.async_show_form(
            step_id="program_minutes",
            data_schema=schema,
            description_placeholders={
                "order": ", ".join(names[zone_id] for zone_id in order)
            },
        )

    async def async_step_remove_program(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Remove one or more programs."""
        if user_input is not None:
            remove = set(user_input[CONF_PROGRAMS])
            programs = [p for p in self._programs if p[CONF_PROGRAM_ID] not in remove]
            return self._save(**{CONF_PROGRAMS: programs})

        schema = vol.Schema(
            {
                vol.Required(CONF_PROGRAMS): SelectSelector(
                    SelectSelectorConfig(
                        options=self._program_choices(),
                        multiple=True,
                        mode=SelectSelectorMode.LIST,
                    )
                )
            }
        )
        return self.async_show_form(step_id="remove_program", data_schema=schema)
