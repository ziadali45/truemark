# Scheduling reports

All scheduling reports accept `--as-of YYYY-MM-DD` (default today) and
`--json`. They only consider open jobs (`received`, `scheduled`,
`in_progress`, `on_hold`, `awaiting_review`); completed and cancelled
jobs never appear.

```sh
truemark --db lab.db schedule risk --within-days 7
truemark --db lab.db schedule workload --active-only
truemark --db lab.db schedule standard-impact --within-days 30
truemark --db lab.db schedule escalation
```

- `schedule risk` lists open jobs promised on or before
  `as_of + within-days`, most urgent first. Jobs already past their
  promised date are included with `overdue: yes` and a negative
  `days_until_promised`. Open jobs without a promised date are excluded
  rather than guessed at.
- `schedule workload` shows open, overdue and unpromised job counts per
  technician in one aggregate query, busiest first. Technicians with no
  open jobs appear with zero counts so they are visible for assignment;
  `--active-only` hides deactivated technicians.
- `schedule standard-impact` lists active reference standards expiring
  on or before the horizon that open jobs still depend on, with the
  number of affected jobs and the earliest promised date among them.
  Already-expired standards are flagged, because their open jobs cannot
  be completed against them. A standard with no open jobs is excluded.
- `schedule escalation` lists open jobs past their promised date, worst
  first, with a level: `warning` up to a week late, `escalated` up to a
  month, `critical` beyond that. Unassigned overdue jobs are included
  with no technician rather than hidden.

- `schedule forecast` buckets instruments coming due by week so
  staffing can be planned before the queue forms; overdue
  instruments are carried into the first week explicitly.
- `schedule optimise` expresses each active technician's open queue
  as estimated minutes and weeks of their own weekly capacity, so a
  deep queue beside an idle colleague is visible as imbalance.
- `schedule moves` suggests latest-promised jobs to move from the
  deepest queue to a competent colleague, only where the move
  actually reduces the deepest backlog.
- `schedule unassigned` lists unassigned open jobs by promise
  urgency with the least-loaded competent technician suggested.
- `schedule balance` tiers each queue idle, balanced, loaded or
  overloaded by backlog weeks. `schedule rebalance-suggestions`
  shows improving moves with both queues' backlog before and
  after; `schedule rebalance-apply` moves one job under guard
  (movable status, active competent target, and the move must
  not leave the target deeper than the source was, unless
  `--override-guard` is passed with its `--note` reason), and
  `schedule rebalance-apply-suggested` applies the suggestion
  list in order, skipping any move a guard refuses.
  `schedule rebalance-moves` is the audit list of applied moves.
- `schedule move-run-record` freezes the current `schedule moves`
  suggestions as a dated run (`--valid-days`, default 7) so a
  decision taken in a meeting can be applied later; recording a
  run with no improving moves is refused. `schedule move-runs`
  and `schedule move-lines` read runs and their lines back.
  `schedule move-apply-line` applies one frozen line and
  `schedule move-apply-run` applies every pending line in order,
  skipping stale ones with the refusal recorded on the line:
  both re-check the guards live — run in date, job still with
  the suggested source, movable status, active competent target,
  no churn — so a frozen suggestion is never applied on stale
  evidence. `schedule move-expire` expires open runs past their
  date with their pending lines, and `schedule move-summary`
  totals runs and lines by status.

A negative `--within-days` is refused with exit code `2`.
