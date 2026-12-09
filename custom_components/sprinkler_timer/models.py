"""Data models for the Sprinkler Timer integration."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

from .const import (
    CONF_PROGRAM_DAYS,
    CONF_PROGRAM_GAP,
    CONF_PROGRAM_ID,
    CONF_PROGRAM_NAME,
    CONF_PROGRAM_SEQUENCE,
    CONF_PROGRAM_START,
    CONF_STEP_MINUTES,
    CONF_STEP_ZONE,
    CONF_ZONE_ENABLED,
    CONF_ZONE_ENTITY,
    CONF_ZONE_HARD_LIMIT,
    CONF_ZONE_ID,
    CONF_ZONE_MANUAL_MINUTES,
    CONF_ZONE_MAX_RUN,
    CONF_ZONE_NAME,
    DEFAULT_GAP_SECONDS,
    DEFAULT_HARD_LIMIT_MINUTES,
    DEFAULT_MANUAL_MINUTES,
    DEFAULT_MAX_RUN_MINUTES,
    WEEK_DAYS,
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
    program_id: str | None = None


@dataclass(frozen=True)
class ProgramStep:
    """One zone in a program's sequence."""

    zone_id: str
    minutes: float


@dataclass(frozen=True)
class Program:
    """A schedule that runs a sequence of zones from a start time."""

    id: str
    name: str
    days: tuple[str, ...]
    start_time: time
    sequence: tuple[ProgramStep, ...]
    gap_seconds: float = DEFAULT_GAP_SECONDS

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Program:
        """Build a program from stored options."""
        return cls(
            id=data[CONF_PROGRAM_ID],
            name=data[CONF_PROGRAM_NAME],
            days=tuple(data.get(CONF_PROGRAM_DAYS, [])),
            start_time=time.fromisoformat(data[CONF_PROGRAM_START]),
            sequence=tuple(
                ProgramStep(step[CONF_STEP_ZONE], float(step[CONF_STEP_MINUTES]))
                for step in data.get(CONF_PROGRAM_SEQUENCE, [])
            ),
            gap_seconds=float(data.get(CONF_PROGRAM_GAP, DEFAULT_GAP_SECONDS)),
        )

    def runs_on(self, day: date) -> bool:
        """Return True if the program is scheduled on this date."""
        return WEEK_DAYS[(day.weekday() + 1) % 7] in self.days

    def next_start(self, now: datetime) -> datetime | None:
        """Return the next start after ``now`` (a local, aware datetime)."""
        if not self.days or not self.sequence:
            return None
        for offset in range(8):
            day = now.date() + timedelta(days=offset)
            if not self.runs_on(day):
                continue
            start = datetime.combine(day, self.start_time, tzinfo=now.tzinfo)
            if start > now:
                return start
        return None
