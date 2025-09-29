# Calibration procedure templates

A procedure template describes the measurement points for one instrument
type and the minimum technician competency needed to run it.

```sh
truemark --db lab.db instrument create --actor alice --customer 1 \
  --code CAL-1 --description Caliper --serial SN-1 --interval-months 12 \
  --type caliper
truemark --db lab.db procedure create --actor alice --code PROC-CAL \
  --name "Caliper calibration" --type caliper --required-level 3
truemark --db lab.db procedure add-point --actor alice --procedure 1 \
  --label P1 --nominal 10 --unit mm --tolerance-plus 0.5 \
  --tolerance-minus 0.5 --uncertainty 0.1
truemark --db lab.db job apply-procedure 1 --actor alice --procedure 1
```

- Instruments carry an optional `--type`; a template only applies to a
  job whose instrument type matches exactly. An instrument with no type
  matches nothing, so a template is never applied by accident.
- Template points use the same exact-decimal validation as job
  measurement points: positive tolerances, non-negative uncertainty,
  unique labels within the template.
- Applying a template copies its points onto the job in one transaction
  and records the procedure on the job. It is refused for completed or
  cancelled jobs, jobs already following a procedure, inactive or empty
  templates, and jobs that already have a point with a clashing label.
- Competency is enforced three times: when the template is applied, when
  a technician is assigned to a job that follows a procedure, and again
  when such a job is completed. A technician below the required level is
  refused with exit code `1` and error code `competency`.
- Deactivating a procedure stops new points and new applications; jobs
  already following it keep their copied points and their competency
  requirement.

## Execution checklists

A checklist template belongs to a procedure and lists the bench steps
that procedure demands, in order (`checklist template-create`,
`checklist step-add`, `checklist steps`, `checklist templates`).
Applying a procedure starts its active, non-empty templates on the job
automatically; a template created later is started explicitly with
`checklist start`. Each step is signed off during execution with
`checklist sign` (result `pass`, `fail` or `na`, with actor and day):
earlier required steps must be signed first, `fail` and `na` require a
note, and re-signing a step corrects the record with the change in the
audit trail. A job cannot complete while a started checklist has
required steps unsigned or failed (exit code `1`, error code
`checklist_incomplete`); optional steps never block. `checklist status`
shows progress for one job and `checklist report` lists every open
checklist, oldest first.

## Data-entry validation rules

An entry rule (`entry-rule create`) states what a reading for one
parameter in one unit may look like: the plausible range, an optional
resolution step readings must land on, and an optional maximum number
of significant digits. Points carry a parameter (`--parameter` on
`procedure add-point` and `measurement add`; applying a procedure
copies it onto the job). Recording a reading on such a point is
refused with error code `entry_rule_violation` when it breaks the
active rule, naming every violation; points without a parameter, or
parameters without an active rule, are unchecked. `entry-rule check`
dry-runs a value against its rule (exit `1` when it would be refused),
and `entry-rule update` revises bounds, step or digits (`--resolution ""`
and `--sig-digits 0` clear those limits).
