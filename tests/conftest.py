"""Shared test fixtures."""

from __future__ import annotations

from typing import Any

import pytest
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.setup import async_setup_component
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


PROGRAMS = [
    {
        "id": "p1",
        "name": "Morning",
        "days": ["mon", "wed", "fri"],
        "start_time": "05:30:00",
        "gap_seconds": 5,
        "sequence": [
            {"zone_id": "z1", "minutes": 10},
            {"zone_id": "z2", "minutes": 15},
            {"zone_id": "z3", "minutes": 25},
        ],
    },
    {
        "id": "p2",
        "name": "Evening",
        "days": ["mon"],
        "start_time": "05:40:00",
        "gap_seconds": 0,
        "sequence": [{"zone_id": "z2", "minutes": 3}],
    },
]


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Load integrations from custom_components in every test."""
    return


FAKE_OUTPUTS = {"switch.front", "switch.back", "switch.lawn", "valve.garden"}


@pytest.fixture
async def outputs(hass: HomeAssistant) -> list[tuple[str, str]]:
    """Fake switch and valve services that record calls and set states.

    The switch component is set up first so that the integration's own
    switches still work; calls for them are passed to the real entity.
    """
    assert await async_setup_component(hass, "switch", {})
    calls: list[tuple[str, str]] = []

    def make(domain: str, service: str, new_state: str):
        async def handler(call: ServiceCall) -> None:
            entity_ids = call.data["entity_id"]
            if isinstance(entity_ids, str):
                entity_ids = [entity_ids]
            for entity_id in entity_ids:
                if entity_id in FAKE_OUTPUTS:
                    calls.append((entity_id, new_state))
                    hass.states.async_set(entity_id, new_state, context=call.context)
                    continue
                entity = hass.data["entity_components"][domain].get_entity(entity_id)
                await getattr(entity, f"async_{service}")()

        hass.services.async_register(domain, service, handler)

    make("switch", "turn_on", "on")
    make("switch", "turn_off", "off")
    make("valve", "open_valve", "open")
    make("valve", "close_valve", "closed")

    hass.states.async_set("switch.front", "off")
    hass.states.async_set("switch.back", "off")
    hass.states.async_set("switch.lawn", "off")
    hass.states.async_set("valve.garden", "closed")
    return calls


@pytest.fixture
async def controller_entry(hass: HomeAssistant, outputs: list[Any]) -> MockConfigEntry:
    """A loaded controller with three zones."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Yard",
        options={"week_start": "sun", "zones": ZONES, "programs": PROGRAMS},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
