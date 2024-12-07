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
