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
)

from .const import (
    CONF_WEEK_START,
    CONF_ZONE_ENABLED,
    CONF_ZONE_ENTITY,
    CONF_ZONE_HARD_LIMIT,
    CONF_ZONE_ID,
    CONF_ZONE_MANUAL_MINUTES,
    CONF_ZONE_MAX_RUN,
    CONF_ZONE_NAME,
    CONF_ZONES,
    DEFAULT_HARD_LIMIT_MINUTES,
    DEFAULT_MANUAL_MINUTES,
    DEFAULT_MAX_RUN_MINUTES,
    DEFAULT_WEEK_START,
    DOMAIN,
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

    @property
    def _zones(self) -> list[dict[str, Any]]:
        return list(self.config_entry.options.get(CONF_ZONES, []))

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
            menu += ["edit_zone", "remove_zone"]
        return self.async_show_menu(step_id="init", menu_options=menu)

    async def async_step_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit the controller settings."""
        if user_input is not None:
            return self._save(**user_input)

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_WEEK_START,
                    default=self.config_entry.options.get(
                        CONF_WEEK_START, DEFAULT_WEEK_START
                    ),
                ): WEEK_START_SELECTOR,
            }
        )
        return self.async_show_form(step_id="settings", data_schema=schema)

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
            else:
                zone = {
                    CONF_ZONE_ID: self._editing_id or uuid.uuid4().hex,
                    CONF_ZONE_NAME: name,
                    CONF_ZONE_ENTITY: user_input[CONF_ZONE_ENTITY],
                    CONF_ZONE_MANUAL_MINUTES: user_input[CONF_ZONE_MANUAL_MINUTES],
                    CONF_ZONE_MAX_RUN: user_input[CONF_ZONE_MAX_RUN],
                    CONF_ZONE_HARD_LIMIT: user_input[CONF_ZONE_HARD_LIMIT],
                    CONF_ZONE_ENABLED: user_input[CONF_ZONE_ENABLED],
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
            return self._save(**{CONF_ZONES: zones})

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
