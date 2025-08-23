# Environmental conditions

Calibration results are only meaningful inside the conditions the
procedure assumes. Truemark records lab condition readings, states
per-procedure limits, and applies a completion policy.

## Recording readings

```sh
truemark environment record --actor alice --location lab-a \
    --temperature 21.5 --humidity 45 --on 2026-12-10
truemark environment latest --location lab-a
truemark environment list --location lab-a
```

Temperature (degrees Celsius, -50 to 80) and relative humidity
(percent, 0 to 100) are exact decimals, never floats. Readings are
per location and append-only; the latest reading on or before a day
is what that day's work is judged against.

## Procedure limits and policy

```sh
truemark procedure env-limits 1 --actor alice \
    --temp-min 20 --temp-max 24 --humidity-max 60 --policy block
truemark environment check --procedure 1 --on 2026-12-11
```

Each bound is optional; an unset bound is not checked. The policy
decides what completion does with a missing or out-of-limits
reading:

- `off` — never check.
- `warn` (default) — completion proceeds, and the violations are
  written into the job's audit detail.
- `block` — completion is refused until an in-limits reading exists
  on or before the completion day.

Jobs without a procedure are unchecked. `environment check` reports
the assessment without changing anything: the reading used, whether
it is inside the limits, and each violation named with both values.

## Reports

- `report environment` summarises readings per location: count,
  temperature and humidity minima, maxima and exact averages, and
  the last recorded day.
- `report environment-history --from YYYY-MM-DD --to YYYY-MM-DD`
  lists readings in a range, optionally for one `--location`, for
  compliance review.

## Alarm rules and events

Procedure limits judge one completion; alarm rules watch a
location continuously. A rule states temperature and humidity
bounds, a severity, and how many consecutive breaching readings
open an alarm, so a door-open spike does not page anyone but a
sustained excursion does:

```sh
truemark environment alarm-rule-create --actor alice --code ALM-A \
    --location lab-a --temp-max 24 --humidity-max 60 \
    --severity critical --sustained 2
truemark environment alarm-evaluate --actor alice
truemark environment alarms --status open
truemark environment alarm-ack 1 --actor bob --on 2026-12-11
truemark environment alarm-summary --as-of 2026-12-11
```

Evaluation is explicit — run it by hand or from cron after
readings are recorded. It opens at most one live event per rule
and location, refreshes its breach count while the excursion
continues, and auto-resolves it when the latest reading is back
inside every bound. A person may instead resolve manually with
`alarm-resolve`, which requires a note saying why. Acknowledging
records who owns the alarm without closing it. The summary ages
live alarms by severity, location and how long they have been
open, because a month-old critical alarm is a different problem
from one opened this morning.
