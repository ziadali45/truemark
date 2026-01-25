# Traceability chains and recall

A reference standard calibrated in-house points at the standard it was
calibrated against. A standard with no parent is a chain root: its
traceability rests on the external reference recorded at creation.

## Linking a chain

```sh
truemark --db lab.db standard set-parent 2 --actor alice --parent 1
truemark --db lab.db standard chain 2
truemark --db lab.db standard set-parent 2 --actor alice --clear
```

Linking refuses self-reference, cycles, unit mismatches, and a parent
that was not in calibration on the day the child standard was
calibrated. The chain command lists links from the working standard
up to the root.

## Lineage graph export

For an audit pack or a wall chart, the whole lineage exports as a
graph — every standard, the standard it was calibrated against,
and node health (in calibration, expired, retired, not yet
calibrated) judged on the as-of day:

```sh
truemark --db lab.db standard graph-dot --as-of 2026-12-25 > lineage.dot
truemark --db lab.db standard graph-json --standard 2 --as-of 2026-12-25
truemark --db lab.db standard graph-summary --as-of 2026-12-25
```

DOT output is deterministic (nodes in depth/code order, edges
child-to-parent, roots double-circled, health as node colour), so
diffing two exports shows exactly which link changed. Scoping to
one standard with `--standard` keeps its chain to the root plus
every descendant calibrated against it. The JSON form carries the
same nodes and edges plus summary counts for other tooling.

## Certification gate

Issuing a certificate validates the whole chain on the issue date,
not just the working standard: every link must be active and in
calibration, and each ancestor must have been in calibration when
its child was calibrated. A broken or expired link blocks the
certificate with the offending standard named.

## Out-of-tolerance findings

When a standard is later found out of tolerance, record a finding:

```sh
truemark --db lab.db standard finding --actor alice --code FIND-1 \
  --standard 1 --found-on 2026-12-20 --deviation 0.021 \
  --description "Gauge block stack reads 0.021 mm high at 25 mm"
truemark --db lab.db standard findings --open-only
truemark --db lab.db standard impact 1 --json
```

The impact report lists every certificate and job supported by that
standard — or by a standard calibrated against it — from its last
calibration (the last moment it was known good) to the day the fault
was found, plus the customers affected. Open jobs are included: they
must switch standards before completion.

## Raising nonconformances

```sh
truemark --db lab.db standard raise-recall 1 --actor alice --severity major
```

This raises one nonconformance per affected completed job, coded
`RECALL-<finding>-<job>`. It is idempotent: re-running skips jobs
already raised and reports both counts, so it can be run again when
new affected work surfaces.

Close the finding once affected work has been dispositioned:

```sh
truemark --db lab.db standard close-finding 1 --actor alice \
  --resolution "Certificates reviewed; two recalibrated, none recalled" \
  --closed-on 2026-12-22
```

## Recall cases

A finding's impact can be opened as a tracked recall case. Opening
snapshots one party row per affected certificate (plus completed
jobs not yet certificated), and only one case per finding may be
open at a time:

```sh
truemark --db lab.db standard recall-open 1 --actor alice \
  --code RECALL-1 --on 2026-12-21 --due-on 2027-01-20
truemark --db lab.db standard recall-parties 1
truemark --db lab.db standard recall-notify 1 --actor alice \
  --on 2026-12-22 --channel email
truemark --db lab.db standard recall-ack 1 --actor alice \
  --on 2026-12-23 --by qa@acme
truemark --db lab.db standard recall-return 1 --actor alice \
  --on 2026-12-27 --status returned
truemark --db lab.db standard recall-return 1 --actor alice \
  --on 2027-01-05 --status recalibrated
truemark --db lab.db standard recall-progress 1
truemark --db lab.db standard recall-overdue --as-of 2027-01-25
truemark --db lab.db standard recall-close 1 --actor alice \
  --on 2027-01-10 --resolution "All parties recalibrated"
truemark --db lab.db standard recall-add-party 1 --actor alice \
  --customer ACME --instrument CAL-9 --job JOB-9 --certificate CERT-9 \
  --note "Surfaced by descendant-standard review"
truemark --db lab.db standard recall-customers
truemark --db lab.db standard recall-list --status open
truemark --db lab.db standard recall-show 1
```

The sequence is enforced per party: acknowledgement requires a
recorded notification, return requires acknowledgement, and
recalibration requires the return. `waived` and `not_required`
dispositions need a note explaining why. A case closes only when
every party is notified, acknowledged and dispositioned; the
refusal names who is still outstanding, and the overdue report
lists open cases past due with their outstanding counts.

## Intermediate checks and quarantine

Between calibrations, a standard or an equipment asset is checked
against a known value on a fixed interval. A check plan names the
target, interval, method and acceptance limit; recording a result
computes the deviation and pass/fail — neither is typed in:

```sh
truemark --db lab.db check plan-create --actor alice --code CHK-GB \
  --standard 1 --interval-days 30 --limit 0.01 --unit mm \
  --method "25 mm gauge block" --starts-on 2026-12-01
truemark --db lab.db check record --actor alice --plan 1 \
  --on 2026-12-02 --measured 25.004 --expected 25
truemark --db lab.db check due --as-of 2026-12-20 --within-days 14
truemark --db lab.db check trend --plan 1
```

The due date is one interval after the last pass (or the plan
start); a failure does not push it out. A failed check quarantines
the target in a register: job creation, assignment and completion
refuse a quarantined standard, and a quarantined asset cannot
return to service. Only a passing recheck by a second person
releases the quarantine — the person whose check failed cannot
clear their own finding. `check quarantines` is the register,
`check trend` shows drift, consecutive failures and compliance per
plan, and `check summary` is the headline compliance rate.
