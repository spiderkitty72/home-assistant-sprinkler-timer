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
    DEFAULT_GAP_SECONDS,
    DEFAULT_HARD_LIMIT_MINUTES,
    DEFAULT_MANUAL_MINUTES,
    DEFAULT_MAX_RUN_MINUTES,
    RATE_IN_PER_MINUTE,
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
    depth_goal: bool = False
    weekly_goal_in: float = 0.0
    rate_in_per_hour: float = 0.0
    goal_can_raise_max: bool = False

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Zone:
        """Build a zone from stored options."""
        rate = float(data.get(CONF_ZONE_RATE, 0.0))
        if data.get(CONF_ZONE_RATE_UNIT) == RATE_IN_PER_MINUTE:
            rate *= 60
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
            depth_goal=bool(data.get(CONF_ZONE_DEPTH_GOAL, False)),
            weekly_goal_in=float(data.get(CONF_ZONE_WEEKLY_GOAL, 0.0)),
            rate_in_per_hour=rate,
            goal_can_raise_max=bool(data.get(CONF_ZONE_GOAL_RAISES_MAX, False)),
        )

    @property
    def uses_depth(self) -> bool:
        """Return True if run times are calculated from the depth goal."""
        return self.depth_goal and self.rate_in_per_hour > 0

    @property
    def cap_minutes(self) -> float:
        """Return the longest a single run may be."""
        if self.uses_depth and self.goal_can_raise_max:
            return self.hard_limit_minutes
        return min(self.max_run_minutes, self.hard_limit_minutes)

    def capped_seconds(self, minutes: float) -> float:
        """Limit a run to the zone's max run time and hard limit."""
        return max(0.0, min(minutes, self.cap_minutes)) * 60

    def minutes_for_inches(self, inches: float) -> float:
        """Return how long the zone takes to put down ``inches`` of water."""
        if self.rate_in_per_hour <= 0:
            return 0.0
        return inches / self.rate_in_per_hour * 60


@dataclass
class ZoneRun:
    """A queued or active run of one zone."""

    zone_id: str
    seconds: float
    source: str
    gap_seconds: float = 0.0
    program_id: str | None = None
    # Depth goal runs have their length worked out just before they start.
    depth: bool = False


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

    def starts_between(self, start: datetime, end: datetime) -> list[datetime]:
        """Return the program's start times after ``start`` and before ``end``."""
        if not self.days or not self.sequence:
            return []
        starts = []
        day = start.date()
        while day <= end.date():
            if self.runs_on(day):
                when = datetime.combine(day, self.start_time, tzinfo=start.tzinfo)
                if start < when < end:
                    starts.append(when)
            day += timedelta(days=1)
        return starts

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
