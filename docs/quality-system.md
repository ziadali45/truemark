# Quality system: audits, CAPA, documents, people

## Internal audits and CAPA

`internal-audit create` plans an audit with scope, lead auditor
and an optional branch. `internal-audit start`,
`internal-audit raise-finding`, `internal-audit findings`,
`internal-audit close-finding` and `internal-audit complete`
run it; an audit with open major findings cannot complete.
`internal-audit summary`, `internal-audit upcoming`,
`internal-audit programme`, `internal-audit ageing` and
`internal-audit list` report coverage, completion and how long
open findings have waited.

Corrective and preventive actions live under CAPA: `capa create`
links an action to a finding, a nonconformance, or both, with an
owner and due date. `capa complete` and `capa verify` are
separate steps — the owner cannot verify their own action —
and `capa overdue` and `capa list` show what is late. A finding
cannot close while its CAPA actions are unverified.

## Controlled documents

`document create` registers a procedure, work instruction, form,
policy or manual. `document revise` adds a draft revision and
`document approve` approves it (never by its own author),
superseding the previous approved revision and setting the next
review date from the review interval. `document withdraw`,
`document obsolete`, `document revisions`, `document list` and
`document review-due` complete the lifecycle.

## Certifications, training, authorizations

`certification record` stores an external credential with issuer
and expiry; `certification revoke`, `certification list`,
`certification expiring` and `certification coverage` manage its
lifecycle. `training record`, `training list` and
`training summary` track courses and hours per technician.

`authorization grant` authorizes a technician for one procedure
until an expiry date. Once any authorization exists for a
procedure, assignment requires a current active one: expired,
suspended and revoked authorizations block the job.
`authorization status`, `authorization matrix` and
`authorization gaps` maintain and report the matrix, including
procedures nobody is authorized for.
