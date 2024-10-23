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
