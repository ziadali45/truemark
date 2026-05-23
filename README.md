# Truemark

Calibration laboratory operations from the command line: customers,
technicians, reference standards with traceability and expiry, customer
instruments, calibration jobs, measurement points with uncertainty-aware
pass/fail decisions, certificates, nonconformances, due-date scheduling,
multi-branch labs with inter-branch transfers, proficiency testing,
internal audit and CAPA, document control, technician certifications and
procedure authorizations, customer notification batches, report
snapshots, and billing in integer cents with dated exchange rates.

Truemark stores its data in a single SQLite database file created with
`0600` permissions. Every mutation is recorded in an audit trail with a
required actor.

## Install

Requires Python 3.10 or newer, structlog (structured logging) and
sentry-sdk (optional error tracking, off unless
`TRUEMARK_SENTRY_DSN` is set), installed with the package.

```sh
pip install -e .
truemark --db lab.db init
```

To run the test suite, install the pinned dev tools and run pytest.
The recognised path is the `uv.lock` one CONTRIBUTING.md and CI use;
the plain-pip lockfile is only a fallback pin list for environments
without uv:

```sh
uv sync --locked --extra dev
uv run python -m pytest -q
# fallback without uv:
pip install -r requirements-dev.lock
python -m pytest -q
```

## Quick start

```sh
python -m truemark --db lab.db init
python -m truemark --db lab.db customer create --actor alice --code ACME --name "Acme Manufacturing"
python -m truemark --db lab.db customer list
```

## Command overview

Every leaf command accepts `--json`; every mutation requires `--actor`.

| Area | Commands |
| --- | --- |
| Database | `init`, `summary`, `due`, `audit` |
| Scheduling | `schedule risk/workload/standard-impact/escalation/forecast/optimise/moves/unassigned/balance/rebalance-*` |
| Reporting | `report revenue-customer/revenue-period/standard-usage/technicians/customers/invoice-aging/nonconformance-aging` |
| Customers | `customer create/list/show/activate/deactivate` |
| Onboarding | `onboarding start/list/show/steps/complete/waive/progress/finish/abandon/overdue/summary/history` |
| Technicians | `technician create/list/show/deactivate` |
| Reference standards | `standard create/list/show/retire` |
| Instruments | `instrument create/list/show/retire/history-stats/history-fleet/history-risk/history-gaps/history-results/history-types` |
| Jobs | `job create/list/show/assign/transition/apply-procedure/batch-create/batch-list/batch-show/batch-items/batch-run/batch-summary` |
| Procedures | `procedure create/list/show/deactivate/add-point/points/improvement-*` |
| Measurements | `measurement add/list/record` |
| Nonconformances | `nonconformance open/list/close` |
| Certificates | `certificate issue/list/check/verification-code/verification-codes/verification-qr/verify/verification-revoke/verification-summary/guarded-lookup/lookup-*/validity-export/validity-expiring/validity-summary/validity-buckets/validity-csv` |
| Invoices | `invoice create/list/show/transition` |
| Payment plans | `payment-plan create/pay/reschedule/cancel/show/progress/installments/list/overdue/summary` |
| Training plans | `training-plan gaps/open/complete/waive/finish/cancel/show/items/list/progress/overdue/summary` |
| Import | `import customers/instruments/standards/bundle` |
| Export | `export jobs/certificates/invoices/due/bundle` |
| Backup | `backup create/verify`, `restore` |
| Branches | `branch create/list/show/assign-*`, `transfer dispatch/receive/cancel/list` |
| Proficiency | `pt create-round/open/close/record/scored/report` |
| Quality system | `internal-audit plan/start/complete`, `capa create/complete/verify`, `document create/approve/review-due/section-add/sections/section-copy/section-remove/diff/diff-summary/approval-workload/approval-aging/approval-summary` |
| Credentials | `certification record/list/revoke/expiring`, `training record/list`, `authorization grant/status/matrix` |
| Notifications | `notification generate-due/generate-certificates/generate-overdue/export/acknowledge` |
| Snapshots | `snapshot capture/list/show/compare` |
| Currency | `currency set-rate/list/convert/outstanding` |
| Portal | `portal pack`, `instrument timeline/gaps` |
| Commercial | `quotation create/accept`, `contract create/suspend/escalation-create/escalation-list/escalation-preview/escalation-apply/escalation-retire`, `tax rate/jurisdiction-create/jurisdictions/rate-add/rates/profile-set/profile/preview/report`, `standard-order create/receive` |
| People | `competency grant/list`, `health` |
| Subcontracting | `subcontract add-lab/labs/send/return/list/overdue/evaluate/evaluations/standing/evaluations-due/audit-plan/audit-schedule/audit-reschedule/audit-complete/audit-cancel/audits/audit-overdue` |
| SLA | `sla summary/technicians/branches/forecast/breach-projection/customer-risk/forecast-record/forecast-runs/forecast-lines/forecast-accuracy/terms/assess-credit/list/settle-credit/credit-balance` |
| Retention | `retention report/policy/policies/hold/holds/release-hold/archive-assess/archive-batches/archive-approve/archive-reject/archive-complete/archive-summary/archive-search/drill-schedule/drills/drill-complete/drill-cancel/drills-overdue/drill-summary` |
| Activity | `activity actors/actions/entity/days/export/verify/batches/batch` |
| Risks | `risk create/list/status/overdue-reviews/summary` |
| Review | `review pack` |
| Feedback | `feedback record/list/status/summary` |
| Metrics | `metrics show/series/prometheus` |
| Intervals | `interval review/list/decide/history` |
| Assets | `asset acquire/list/show/transition/dispose/events/register/depreciation-*/book-values/write-off/replacement-*` |
| Consumables | `consumable create/receive/issue/adjust/expire/stock/low-stock/expiring`, `customer-asset snapshot-create/declare/reconcile/resolve` |
| Accreditation | `scope create/list/show/check/status/assess/assessments` |
| Audit readiness | `readiness open/list/show/items/complete/waive/score/blockers/close/cancel/overdue/summary/owners/categories` |
| Complaints | `complaint receive/list/show/acknowledge/investigate/respond/close/reject/events/ageing/summary/classify/classification/taxonomy/trend/unclassified/taxonomy-summary` |
| Method validation | `method-validation create/list/show/add-criterion/criteria/record-result/results/verdicts/verdict/approve/reject/summary` |
| Forecasting | `forecast generate/list/show/lines/approve/summary/periods/accuracy/accuracy-lines/scenario-create/scenarios/scenario/simulate/runs/run-weeks/compare-runs/sensitivity` |
| Roster | `roster holiday/holidays/leave-request/leave-list/leave-decide/availability/available/minutes` |
| Pricing | `price-list create/list/show/set-price/items/activate/retire/resolve/changes` |
| Budget templates | `budget-template create/list/show/add-component/components/approve/retire/evaluate/apply/applications/coverage/cross-check/cross-checks/cross-check-summary` |
| Data review | `data-review submit/list/show/checklist/approve/reject/request-changes/add-finding/findings/resolve-finding/queue/workload/stats` |
| OOT impact | `oot open/list/show/points/impact/assess/assessments/decide/notify/link-nc/raise-nc/add-action/actions/complete-action/cancel-action/close/overdue/summary` |
| Monitoring | `check plan-create/plans/plan-show/plan-retire/plan-activate/record/results/due/quarantines/trend/summary`, `environment alarm-rule-create/alarm-rules/alarm-rule-retire/alarm-evaluate/alarms/alarm-ack/alarm-resolve/alarm-summary` |
| Shift handover | `shift create/list/show/add-item/items/acknowledge/resolve-item/close/overdue/summary` |
| Quality objectives | `objective create/list/show/record/compute/measurements/trend/breaches/summary/retire`, `capa effectiveness-schedule/effectiveness-review/effectiveness-list/effectiveness-overdue` |
| Entry rules | `entry-rule create/list/show/update/check/deactivate` |
| Error log | `error list/show/summary/prune` |
| Loans | `loan create/list/show/checkout/return/invoice/cancel/charges/overdue/summary` |
| Intercomparisons | `intercomparison open/record-result/close/cancel/list/show/results/assessment/summary/participant-history/overdue/register-summary` |
| Data quality | `data-quality catalog/rule-pack/rule-create/rules/rule-show/rule-activate/rule-deactivate/rule-retune/preview/evaluate/runs/run-show/summary/findings/finding-show/acknowledge/resolve/waive/severity/entities/effectiveness/trend/suppress/suppressions/suppression-lift` |
| Capacity what-if | `capacity breakeven/required-minutes/demand-cut/levers/plan-create/plans/plan-show/plan-evaluate/plan-compare/plan-adopt/plan-discard/ramp/ramp-weeks/latest-start` |

## Planning ahead

Three reports look forward instead of back, and each one closes
the loop with an audited action:

- **Breach forecasting.** `sla breach-projection` projects every
  open job's completion from that customer's own turnaround
  history (median and p90 over 180 days) and its place in the
  queue, tiered breached, critical, watch, comfortable or
  unpromised. `sla customer-risk` rolls the risk up per customer.
  `sla forecast-record` freezes a projection snapshot and
  `sla forecast-accuracy` scores it once those jobs complete, so
  the forecast itself is measured.
- **Workload balancing.** `schedule balance` tiers each
  technician's queue in weeks of their own capacity.
  `schedule rebalance-suggestions` names moves that actually
  reduce the deepest backlog, with both queues before and after;
  `schedule rebalance-apply` and
  `schedule rebalance-apply-suggested` apply them under guard —
  movable status, active competent target, no churn — and every
  applied move lands in `schedule rebalance-moves` with its
  reason.
- **Equipment replacement.** `asset replacement-scores` weighs
  age against useful life, twelve months of maintenance spend
  and frequency, and current maintenance status.
  `asset replacement-schedule` and `asset replacement-budget`
  project due dates and like-for-like spend by year and
  category. `asset replacement-plan` freezes the score that
  justified the plan — one open plan per asset, so nothing is
  budgeted twice — and transitions record each decision.

Day-to-day procedure for all three is chapter 3 of
`docs/handbook.md`, alongside collections and the audit
programme (chapter 1) and scheduling, competency cover,
certificate lookup and uncertainty review (chapter 2).

## Decision rule

Measurement decisions are guard-banded: a reading passes only when its
whole uncertainty interval lies inside the tolerance band, fails only when
the whole interval lies outside, and is otherwise `indeterminate`. A
certificate can be issued for a completed, measured job with no open
nonconformances and a reference standard that was usable on the issue date;
issuing advances the instrument's next due date by its interval.

See `docs/architecture.md`, `docs/security.md`, `docs/import-export.md`,
`docs/backup-restore.md`, `docs/procedures.md`, `docs/scheduling.md`,
`docs/reporting.md`, `docs/branches.md`, `docs/proficiency.md`,
`docs/quality-system.md`, `docs/notifications.md`,
`docs/planning.md`, `docs/operations.md`, `docs/handbook.md`,
`docs/statistical-review.md` and `docs/traceability.md`. The
full leaf reference is `docs/commands.md`. List commands accept
`--limit`/`--offset` pagination.

## Development

The checks CI enforces, runnable locally with the pinned dev
tools (`uv sync --locked --extra dev`):

```sh
ruff check src tests scripts
ruff format --check src tests scripts
mypy src/truemark
python scripts/check_duplication.py
coverage run -m pytest
coverage report
```

Schema changes are append-only migrations, never edits to a
released one. Duplication and coverage ceilings only ratchet in
the stricter direction. Conventions in full are in
`CONTRIBUTING.md`; the operator procedures are in
`docs/handbook.md` and the weekly cadence in `docs/runbook.md`.

## Exit codes

- `0` — the command answered successfully.
- `1` — a negative or partial answer (for example a blocked certificate).
- `2` — unusable input or environment (bad arguments, invalid values,
  missing database).

## Licence

MIT. See `LICENSE`.
