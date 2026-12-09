# Sprinkler Timer for Home Assistant

A sprinkler timer that works like a traditional irrigation controller: one zone
runs at a time, and programs run a sequence of zones on chosen days from a start
time, each zone for its own duration.

> **Status:** early development. Controllers, zones, manual runs and programs
> (schedules) work. Depth goals, rainfall adjustment and the dashboard card are
> coming in the next milestones.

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

## Zones

Open the controller's **Configure** button to add, edit or remove zones. A zone
is one area watered by one valve. For each zone you set:

| Setting | Default | What it does |
| --- | --- | --- |
| Zone name | | Shown on buttons and the dashboard |
| Valve | | The `switch` or `valve` entity that turns the water on |
| Manual run time | 10 min | How long the zone's Run button waters for |
| Max run time | 30 min | No run of this zone is longer than this |
| Hard limit | 120 min | An absolute limit nothing can go past |
| Enabled | On | Disabled zones are skipped |

## Programs

Programs are added from the same **Configure** menu once you have zones. A
program has:

| Setting | Default | What it does |
| --- | --- | --- |
| Program name | | Shown on the program's entities |
| Days | | The days of the week it runs |
| Start time | 05:00 | When the first zone starts; the rest follow in order |
| Zones | | Pick the zones in the order they should run |
| Gap between zones | 5 s | A pause between zones so pressure can settle |

After picking the zones you set how many minutes each one runs. If a program
comes due while another is still running, it waits and runs right after.

## Entities

Each controller is a device with these entities:

- **Status** sensor: Idle, Running or Paused, with the current zone, source and
  queue as attributes.
- **Time remaining** sensor: minutes left on the running zone.
- **Run _zone_** button for each zone: runs it for its manual run time.
- **Skip zone** button: ends the current zone and moves on.
- **Stop all** button: turns every zone off and clears the queue.
- **Next run** sensor: when the next program starts, with its name.
- **Schedules enabled** switch: turn off to stop all programs from starting
  on their own. Run buttons still work.
- For each program:
  - **_Program_ enabled** switch: turn the program's schedule on or off.
  - **Run _program_** button: run the whole sequence now.
  - **_Program_ multiplier** (0.1x to 3.0x): scales every zone's minutes in
    the program, for example 1.5x in a heat wave.

The switches and multipliers keep their values across restarts.

## How runs behave

- Only one zone per controller is on at a time.
- Pressing a zone's or program's Run button interrupts the running zone, which
  picks up with its remaining time afterwards.
- Manual always wins: if you switch a zone on by hand, the timer leaves it on
  and pauses until you switch it off, then carries on.
- Turning the running zone off by hand ends that run.
- All zones are turned off when Home Assistant starts and when the controller
  reloads (for example after changing its settings).
- Unavailable or disabled zones are skipped.

## Development

```bash
pip install -r requirements_test.txt
pytest
```
