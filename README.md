# Sprinkler Timer for Home Assistant

A sprinkler timer that works like a traditional irrigation controller: one zone
runs at a time, and programs run a sequence of zones on chosen days from a start
time, each zone for its own duration.

> **Status:** early development. Controllers, zones, manual runs, programs,
> depth goals, rainfall adjustment and the dashboard cards work.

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
| Depth goal | Off | Calculate run times from a weekly inches goal |
| Weekly goal | 1.0 in | Inches per week, rain included (depth goal only) |
| Delivery rate | 1.0 in/hr | How fast the zone waters, in in/hr or in/min (depth goal only) |
| Goal can raise max run time | Off | Let runs go past the max, up to the hard limit, to reach the goal |

## Depth goals and rain

Turn on **Depth goal** for areas like grass. Before each run the timer works
out:

1. **Still needed** = weekly goal - rain this week - water already put down
   this week (never below zero).
2. **Inches per run** = still needed / runs of this zone left this week,
   counting every enabled program.
3. **Minutes** = inches per run / delivery rate x 60, capped at the max run
   time (or the hard limit if the goal may raise it).

Example: 1 in/week on Mon, Wed and Fri at 1.5 in/hr is 0.33 in a run, which is
13.3 minutes. If 0.4 in of rain falls by Wednesday, Wednesday and Friday share
the remaining 0.27 in, about 5.3 minutes each. Once the goal is met, the zone
is skipped for the rest of the week. Multipliers don't change depth goal zones.

To measure the delivery rate, set a few straight-sided cups around the zone,
run it for 15 minutes, average the water depth in the cups and multiply by 4
to get inches per hour.

In **Controller settings** you can pick an optional **rain sensor** in inches
(mm also works):

- **Daily total**: the sensor counts today's rain and resets each day. The
  timer adds up each day's highest reading for the week.
- **Weekly total**: the sensor counts this week's rain. Set the controller's
  week start to the day it resets.

Totals reset at midnight on the week start day and survive restarts.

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
  - **_Program_ multiplier** (0.1x to 3.0x): scales the minutes of the basic
    (non depth goal) zones in the program, for example 1.5x in a heat wave.

- **Rain this week** sensor, when a rain sensor is set.
- For each depth goal zone, a **_Zone_ water this week** sensor with the
  goal, rain, still needed, runs left, inches and minutes per run, and whether
  the goal is capped.

The switches and multipliers keep their values across restarts.

## Dashboard cards

The integration ships two cards and loads them automatically, so there is no
resource to add. After installing or updating, refresh your browser. In a
dashboard choose **Add card** and search for "Sprinkler", or add them in YAML:

```yaml
type: custom:sprinkler-timer-zones-card
controller: Front Yard   # optional: leave out to show every controller
expanded: false          # optional: start expanded
```

The **zones card** shows each controller with its status. Tap it to expand the
list of zones. Each zone has its standard run time filled in, which you can
change before pressing **Run**. A running or waiting zone has a **Stop**
button, and a busy controller has **Stop all**.

```yaml
type: custom:sprinkler-timer-schedule-card
controller: Front Yard   # optional
```

The **schedule card** lists each program with its days, an on/off switch, a
**Run now** button, and a table with the start and stop time and minutes of
every zone. Depth goal zones show their calculated minutes ("auto"), or "goal
met" when the week's goal is already reached. Both cards take an optional
`title`.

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
