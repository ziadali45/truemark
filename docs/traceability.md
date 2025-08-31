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
