# Sprinkler Timer for Home Assistant

A sprinkler timer that works like a traditional irrigation controller: one zone
runs at a time, and programs run a sequence of zones on chosen days from a start
time, each zone for its own duration.

> **Status:** early development. This release only creates controllers. Zones,
> programs, the run engine, depth goals, rainfall adjustment and the dashboard
> card are coming in the next milestones.

## Planned features

- Many controllers, each with its own zones, programs and settings.
- Zones: one area on one valve. Assign any `switch` or `valve` entity.
- Programs: days of the week, a start time, and an ordered sequence of zones.
- A multiplier per program for basic (minutes-based) zones.
- Optional per-zone depth goal: a weekly inches goal and delivery rate, with run
  times calculated automatically and reduced by rainfall from a daily or weekly
  rain sensor.
- Safety: a max run time and a hard limit per zone, all zones off at startup,
  and manual control always overrides the schedule.
- A custom dashboard card for creating and editing programs.

## Installation (HACS)

1. In HACS, open the menu and choose **Custom repositories**.
2. Add `https://github.com/spiderkitty72/home-assistant-sprinkler-timer` with
   type **Integration**.
3. Install **Sprinkler Timer** and restart Home Assistant.
4. Go to **Settings > Devices & services > Add integration** and pick
   **Sprinkler Timer**.

## Manual installation

Copy `custom_components/sprinkler_timer` into your Home Assistant
`config/custom_components` folder and restart.

## Setup

When you add the integration, give the controller a name and pick the day your
week starts on (default Sunday). Add the integration again for each extra
controller. The week start can be changed later from the integration's
**Configure** button.

## Development

```bash
pip install -r requirements_test.txt
pytest
```
