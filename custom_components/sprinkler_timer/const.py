"""Constants for the Sprinkler Timer integration."""

from __future__ import annotations

DOMAIN = "sprinkler_timer"

CONF_WEEK_START = "week_start"

WEEK_DAYS = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"]
DEFAULT_WEEK_START = "sun"

DEFAULT_MAX_RUN_MINUTES = 30
DEFAULT_HARD_LIMIT_MINUTES = 120
