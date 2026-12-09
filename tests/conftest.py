"""Shared test fixtures."""

from __future__ import annotations

from typing import Any

import pytest
from homeassistant.core import HomeAssistant, ServiceCall
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sprinkler_timer.const import DOMAIN

ZONES = [
    {
        "id": "z1",
        "name": "Front lawn",
        "entity_id": "switch.front",
        "manual_minutes": 10,
        "max_run_minutes": 30,
        "hard_limit_minutes": 120,
        "enabled": True,
    },
    {
        "id": "z2",
        "name": "Back lawn",
        "entity_id": "switch.back",
        "manual_minutes": 5,
        "max_run_minutes": 30,
        "hard_limit_minutes": 120,
        "enabled": True,
    },
    {
        "id": "z3",
        "name": "Garden",
        "entity_id": "valve.garden",
        "manual_minutes": 45,
        "max_run_minutes": 20,
        "hard_limit_minutes": 120,
        "enabled": True,
    },
]


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Load integrations from custom_components in every test."""
    return


@pytest.fixture
def outputs(hass: HomeAssistant) -> list[tuple[str, str]]:
    """Fake switch and valve services that record calls and set states."""
    calls: list[tuple[str, str]] = []

    def make(domain: str, service: str, new_state: str):
        async def handler(call: ServiceCall) -> None:
            for entity_id in [call.data["entity_id"]]:
                calls.append((entity_id, new_state))
                hass.states.async_set(entity_id, new_state, context=call.context)

        hass.services.async_register(domain, service, handler)

    make("switch", "turn_on", "on")
    make("switch", "turn_off", "off")
    make("valve", "open_valve", "open")
    make("valve", "close_valve", "closed")

    hass.states.async_set("switch.front", "off")
    hass.states.async_set("switch.back", "off")
    hass.states.async_set("valve.garden", "closed")
    return calls


@pytest.fixture
async def controller_entry(hass: HomeAssistant, outputs: list[Any]) -> MockConfigEntry:
    """A loaded controller with three zones."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Yard",
        options={"week_start": "sun", "zones": ZONES},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
