"""Tests for the Sprinkler Timer config and options flows."""

from homeassistant import config_entries
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sprinkler_timer.const import CONF_WEEK_START, DOMAIN


async def _start(hass: HomeAssistant):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )


async def test_create_controller_defaults_to_sunday(hass: HomeAssistant) -> None:
    """A new controller is created with the default week start."""
    result = await _start(hass)
    assert result["type"] is FlowResultType.FORM

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_NAME: "Front yard"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Front yard"
    assert result["options"] == {CONF_WEEK_START: "sun"}


async def test_many_controllers_allowed(hass: HomeAssistant) -> None:
    """Several controllers with different names can be added."""
    MockConfigEntry(domain=DOMAIN, title="Front yard").add_to_hass(hass)

    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_NAME: "Back yard", CONF_WEEK_START: "mon"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["options"] == {CONF_WEEK_START: "mon"}


async def test_duplicate_name_rejected(hass: HomeAssistant) -> None:
    """Two controllers cannot share a name."""
    MockConfigEntry(domain=DOMAIN, title="Front yard").add_to_hass(hass)

    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_NAME: "front yard"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_NAME: "name_exists"}


async def test_blank_name_rejected(hass: HomeAssistant) -> None:
    """A blank name is not accepted."""
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_NAME: "   "}
    )
    assert result["errors"] == {CONF_NAME: "name_required"}


async def test_setup_and_change_week_start(hass: HomeAssistant) -> None:
    """The controller loads, and the options flow changes the week start."""
    entry = MockConfigEntry(
        domain=DOMAIN, title="Front yard", options={CONF_WEEK_START: "sun"}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is config_entries.ConfigEntryState.LOADED

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_WEEK_START: "sat"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options[CONF_WEEK_START] == "sat"
    assert entry.state is config_entries.ConfigEntryState.LOADED

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is config_entries.ConfigEntryState.NOT_LOADED
