"""Data models for the Sprinkler Timer integration."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .const import (
    CONF_ZONE_ENABLED,
    CONF_ZONE_ENTITY,
    CONF_ZONE_HARD_LIMIT,
    CONF_ZONE_ID,
    CONF_ZONE_MANUAL_MINUTES,
    CONF_ZONE_MAX_RUN,
    CONF_ZONE_NAME,
    DEFAULT_HARD_LIMIT_MINUTES,
    DEFAULT_MANUAL_MINUTES,
    DEFAULT_MAX_RUN_MINUTES,
)


@dataclass(frozen=True)
class Zone:
    """One area watered by one valve."""

    id: str
    name: str
    entity_id: str
    max_run_minutes: float = DEFAULT_MAX_RUN_MINUTES
    hard_limit_minutes: float = DEFAULT_HARD_LIMIT_MINUTES
    manual_minutes: float = DEFAULT_MANUAL_MINUTES
    enabled: bool = True

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Zone:
        """Build a zone from stored options."""
        return cls(
            id=data[CONF_ZONE_ID],
            name=data[CONF_ZONE_NAME],
            entity_id=data[CONF_ZONE_ENTITY],
            max_run_minutes=float(data.get(CONF_ZONE_MAX_RUN, DEFAULT_MAX_RUN_MINUTES)),
            hard_limit_minutes=float(
                data.get(CONF_ZONE_HARD_LIMIT, DEFAULT_HARD_LIMIT_MINUTES)
            ),
            manual_minutes=float(
                data.get(CONF_ZONE_MANUAL_MINUTES, DEFAULT_MANUAL_MINUTES)
            ),
            enabled=bool(data.get(CONF_ZONE_ENABLED, True)),
        )

    def capped_seconds(self, minutes: float) -> float:
        """Limit a basic run to the zone's max run time and hard limit."""
        cap = min(self.max_run_minutes, self.hard_limit_minutes)
        return max(0.0, min(minutes, cap)) * 60


@dataclass
class ZoneRun:
    """A queued or active run of one zone."""

    zone_id: str
    seconds: float
    source: str
    gap_seconds: float = 0.0
