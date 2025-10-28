# Uncertainty budgets and decision rules

Every procedure can carry an uncertainty budget: the components that
contribute to measurement uncertainty for that kind of calibration,
following the GUM approach.

## Components

```sh
truemark --db lab.db procedure add-component --actor alice --procedure 1 \
  --name repeatability --kind type_a --distribution normal \
  --estimate 0.03 --degrees-of-freedom 9 \
  --source "10 repeated readings, 2026-12-01"
truemark --db lab.db procedure add-component --actor alice --procedure 1 \
  --name resolution --kind type_b --distribution rectangular \
  --estimate 0.005 --source "0.01 mm display resolution, half-width"
truemark --db lab.db procedure components --procedure 1
```

- `type_a` components come from repeated observations; `type_b` from
  certificates, specifications or judgement.
- The estimate is a standard deviation for `normal`, and a half-width
  for `rectangular` (divided by sqrt(3)), `triangular` (sqrt(6)) and
  `u_shaped` (sqrt(2)) distributions.
- `--sensitivity` scales a component whose input quantity is not the
  measurand itself.
- `--source` records where the estimate came from; an auditor will
  ask.

## Computing the budget

```sh
truemark --db lab.db procedure budget --procedure 1
truemark --db lab.db procedure budget --procedure 1 --coverage-factor 1.96 --json
```

The combined standard uncertainty `u_c` is the root-sum-square of the
sensitivity-weighted standard uncertainties. The expanded uncertainty
is `U = k * u_c` (k defaults to 2, approximately 95% coverage for a
normal measurand). Reported `U` is rounded **up** to two significant
figures, never down. When every component states degrees of freedom,
the Welch-Satterthwaite effective degrees of freedom are reported too.
All arithmetic is exact Decimal; no floats touch an uncertainty value.

The budget unit comes from the procedure's template points. A
procedure whose points use mixed units cannot have one budget and is
refused rather than summed into a meaningless number.

## Decision rules

Each job records the rule it will be certified under:

```sh
truemark --db lab.db job create --actor alice --code JOB-2 --instrument 1 \
  --received-on 2026-12-01 --decision-rule simple
truemark --db lab.db job decision-rule 1 --actor alice --rule simple
```

- `guard_band` (default): pass only when the whole uncertainty
  interval lies inside tolerance, fail only when it lies wholly
  outside, otherwise `indeterminate`.
- `simple`: simple acceptance (shared risk) — the reading itself is
  compared with the tolerance limits, inclusive.

The rule can change while the job is open and is frozen at completion.
Measurement listings decide under the job's recorded rule.

## Certificates

Issuing a certificate freezes the decision rule and, when the job's
procedure has a budget, a snapshot of every component plus the
combined and expanded uncertainty and coverage factor:

```sh
truemark --db lab.db certificate issue --actor alice --job 1 \
  --number CERT-1 --issued-on 2026-12-11 --coverage-factor 2
truemark --db lab.db certificate show 1 --json
```

Later edits to the procedure budget never rewrite an issued
certificate. A job whose procedure has no budget snapshots empty
uncertainty fields rather than invented numbers.

## Reports

```sh
truemark --db lab.db report uncertainty
truemark --db lab.db report understated-uncertainty
```

The register shows each procedure's budget and dominant component.
The understated report flags open-job points claiming less
uncertainty than their budget supports — fix the point or the budget
before certifying. Points whose budget cannot be computed at all
(mixed units, no components) appear in
`report unassessable-uncertainty` with the refusal reason, and the
register's `budget_error` column states it per procedure.

## Budget templates

A budget template is the approved starting budget for one parameter
over a stated range. Draft it, add components, and have a second
person approve it — the creator cannot approve their own template:

```sh
truemark --db lab.db budget-template create --actor alice \
  --code LEN-MM-300 --parameter length --unit mm \
  --range-low 0 --range-high 300
truemark --db lab.db budget-template add-component 1 --actor alice \
  --name repeatability --kind type_a --distribution normal --estimate 0.03
truemark --db lab.db budget-template approve 1 --actor bob --on 2026-12-20
truemark --db lab.db budget-template evaluate 1
truemark --db lab.db budget-template apply 1 --actor alice \
  --procedure 1 --on 2026-12-21
```

Applying copies the components into the procedure's own budget
(`--replace` overwrites an existing one) and records the
application. `budget-template for-value --parameter length
--unit mm --value 250` lists approved templates covering a value,
narrowest range first; `budget-template coverage` shows the
approved range span per parameter.

`budget-template cross-check <id>` runs Monte Carlo propagation
over the template's components and compares the sampled standard
deviation with the analytic combined uncertainty, storing the run
(seed, trials, tolerance) and flagging it divergent when the
relative difference exceeds `--tolerance-pct` (default 2).
`budget-template cross-checks` shows the latest run per template,
worst divergence first (`--divergent-only` filters), and
`budget-template cross-check-summary` totals the runs.
