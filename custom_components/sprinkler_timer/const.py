"""Constants for the Sprinkler Timer integration."""

from __future__ import annotations

DOMAIN = "sprinkler_timer"

CONF_WEEK_START = "week_start"
CONF_ZONES = "zones"

CONF_ZONE_ID = "id"
CONF_ZONE_NAME = "name"
CONF_ZONE_ENTITY = "entity_id"
CONF_ZONE_MAX_RUN = "max_run_minutes"
CONF_ZONE_HARD_LIMIT = "hard_limit_minutes"
CONF_ZONE_MANUAL_MINUTES = "manual_minutes"
CONF_ZONE_ENABLED = "enabled"
CONF_ZONE_DEPTH_GOAL = "depth_goal"
CONF_ZONE_WEEKLY_GOAL = "weekly_goal_in"
CONF_ZONE_RATE = "delivery_rate"
CONF_ZONE_RATE_UNIT = "rate_unit"
CONF_ZONE_GOAL_RAISES_MAX = "goal_can_raise_max"

RATE_IN_PER_HOUR = "in_hr"
RATE_IN_PER_MINUTE = "in_min"
RATE_UNITS = [RATE_IN_PER_HOUR, RATE_IN_PER_MINUTE]

CONF_RAIN_SENSOR = "rain_sensor"
CONF_RAIN_SENSOR_TYPE = "rain_sensor_type"
RAIN_DAILY = "daily"
RAIN_WEEKLY = "weekly"
RAIN_SENSOR_TYPES = [RAIN_DAILY, RAIN_WEEKLY]

CONF_PROGRAMS = "programs"
CONF_PROGRAM_ID = "id"
CONF_PROGRAM_NAME = "name"
CONF_PROGRAM_DAYS = "days"
CONF_PROGRAM_START = "start_time"
CONF_PROGRAM_SEQUENCE = "sequence"
CONF_PROGRAM_GAP = "gap_seconds"
CONF_STEP_ZONE = "zone_id"
CONF_STEP_MINUTES = "minutes"

DEFAULT_GAP_SECONDS = 5
DEFAULT_MULTIPLIER = 1.0
MIN_MULTIPLIER = 0.1
MAX_MULTIPLIER = 3.0

WEEK_DAYS = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"]
DEFAULT_WEEK_START = "sun"

DEFAULT_MAX_RUN_MINUTES = 30
DEFAULT_HARD_LIMIT_MINUTES = 120
DEFAULT_MANUAL_MINUTES = 10

STATUS_IDLE = "idle"
STATUS_RUNNING = "running"
STATUS_PAUSED = "paused"
STATUSES = [STATUS_IDLE, STATUS_RUNNING, STATUS_PAUSED]

SOURCE_MANUAL = "manual"
SOURCE_PROGRAM = "program"


def signal_update(entry_id: str) -> str:
    """Dispatcher signal sent when a controller's state changes."""
    return f"{DOMAIN}_{entry_id}_update"
