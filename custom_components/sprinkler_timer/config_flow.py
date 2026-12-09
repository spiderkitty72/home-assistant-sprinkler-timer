"""Config flow for the Sprinkler Timer integration."""

from __future__ import annotations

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
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .const import CONF_WEEK_START, DEFAULT_WEEK_START, DOMAIN, WEEK_DAYS

WEEK_START_SELECTOR = SelectSelector(
    SelectSelectorConfig(
        options=WEEK_DAYS,
        mode=SelectSelectorMode.DROPDOWN,
        translation_key=CONF_WEEK_START,
    )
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
                    options={CONF_WEEK_START: user_input[CONF_WEEK_START]},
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
    """Change controller settings. Zones and programs are added in later milestones."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit the controller settings."""
        if user_input is not None:
            return self.async_create_entry(
                data={**self.config_entry.options, **user_input}
            )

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
        return self.async_show_form(step_id="init", data_schema=schema)
