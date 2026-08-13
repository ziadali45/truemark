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
open findings have waited. The annual programme is planned by
risk with `internal-audit plan-entry` (critical areas monthly,
low-risk areas yearly), and `internal-audit coverage` shows
planned-to-date versus completed audits per area and clause.
Each planned date becomes a real audit with
`internal-audit programme-schedule`, or an existing audit is
attached with `internal-audit programme-link` (its scope must
name the area). `internal-audit programme-outcomes` reads each
date's status and conclusion back from the linked audit, and
`internal-audit programme-sync` re-derives the entry status —
scheduled once any date is linked, completed when every date's
audit has completed. Cancelling a linked audit frees its date
for a replacement. Recurrence is read with
`internal-audit finding-recurrence` (the same clause failing
across audits, with repeat-after-closure flagged),
`internal-audit clause-history` for one clause's full trail and
`internal-audit finding-trend` for the quarterly flow. A
qualifying repeat is frozen with `internal-audit finding-escalate`,
listed by `internal-audit finding-escalations`, summarised by
level with `internal-audit escalation-summary` and worked through
`internal-audit finding-escalation-transition`. Audit analytics
judge the system: `internal-audit closure-pace`,
`internal-audit auditors`, `internal-audit evidence-quality`,
`internal-audit scope-load` and `internal-audit ageing-bands`.

Corrective and preventive actions live under CAPA: `capa create`
links an action to a finding, a nonconformance, or both, with an
owner and due date. `capa complete` and `capa verify` are
separate steps — the owner cannot verify their own action —
and `capa overdue` and `capa list` show what is late. A finding
cannot close while its CAPA actions are unverified. After
verification, `capa effectiveness-schedule` sets criteria and a
due date for checking the fix held; `capa effectiveness-review`
records effective or ineffective (ineffective reopens the work as
a new corrective action, and a closed finding with it), while
`capa effectiveness-list` and `capa effectiveness-overdue` chase
checks nobody has reviewed yet. Shift handovers (`shift create`,
`shift add-item`, `shift acknowledge`, `shift overdue`) and
quality objectives (`objective create`, `objective record`,
`objective compute`, `objective trend`, `objective breaches`)
keep the same discipline for daily operations and KPIs.

## Second-person data review

Before a job completes, its readings can be checked by someone
other than the person who took them. Once the job is
`awaiting_review`, `data-review submit JOB_ID --reviewer NAME`
hands it to a named reviewer — never the submitter — and only
that reviewer may decide it. `data-review checklist REVIEW_ID`
computes the approval conditions from the job itself: every
point measured as-found and as-left, a positive uncertainty on
each point, a reference standard usable on the day, a technician
assigned, no open nonconformances and no unresolved major
findings. Approval (`data-review approve`) refuses while any
line fails.

The reviewer records objections with `data-review add-finding`
(categorised, minor or major); major findings block approval
until the submitter resolves them with
`data-review resolve-finding` — the raiser cannot clear their
own finding. `data-review reject` and
`data-review request-changes` both send the job back to
`in_progress` with the reason on the review row, and the
resubmission is a fresh review, so the history of attempts is
never overwritten.

Submission binds completion: a job whose latest review is
pending, rejected or changes-requested cannot complete, and an
approved review is rechecked on the completion day, so readings
edited after approval reopen the gate. Jobs never submitted
complete under the older gates alone. `data-review queue`
shows what is waiting and how long (fresh, ageing, overdue),
`data-review workload` shows who is carrying it, and
`data-review stats` reports the approval rate and decision
turnaround; `data-review list` and `data-review show` browse
the record.

## Out-of-tolerance impact

When an instrument arrives reading outside its tolerance band, the
results issued since its previous calibration are suspect.
`oot open --job ID --code CODE --opened-on DATE` opens a case from
the job's failed as-found points — it refuses a job with none, and
a second open case for the same job. Severity comes from the worst
deviation ratio (deviation over the tolerance on the violated
side): marginal to 1.25, major to 2, critical beyond. The impact
window runs from the instrument's previous completed calibration
to the opening day, or `--lookback-days` when that history is not
the right bound. `oot points` shows the failed readings, `oot
impact` lists the current certificates and completed jobs inside
the window with their customers, and `oot assess` snapshots those
counts so the decision can be audited against what was known.

`oot decide` records the risk decision — `no_impact`,
`notify_customer`, `recall_certificates` or `repeat_calibration`
— and refuses to run before an assessment exists. Every decision
except `no_impact` obliges telling the customer, recorded with
`oot notify --channel email|phone|letter|portal|in_person`.
Follow-up work is tracked as owned, dated actions (`oot
add-action`, `oot complete-action`, `oot cancel-action`, `oot
overdue`), and a nonconformance can be raised from the case
(`oot raise-nc`) or linked from the job (`oot link-nc`). `oot
close` refuses until the decision exists, the customer has been
told when required, and no action is still open. `oot list`,
`oot show`, `oot assessments`, `oot actions` and `oot summary`
(severity, decision and open-case ageing) browse the record.

## Controlled documents

`document create` registers a procedure, work instruction, form,
policy or manual. `document revise` adds a draft revision and
`document approve` approves it (never by its own author),
superseding the previous approved revision and setting the next
review date from the review interval. `document withdraw`,
`document obsolete`, `document revisions`, `document list` and
`document review-due` complete the lifecycle.

For multi-step sign-off, `document chain-start <revision>` routes a
draft through ordered `--step role:assignee:YYYY-MM-DD` entries
(reviewers first, an approver last, never the author), optionally
with a scheduled `--effective-on` date. `document chain-decide`
approves or rejects the current step — only its assignee, only in
order; rejection needs a `--comment` and returns the revision to
the author. Final approval supersedes the previous revision.
`document chain-steps`, `document chain-cancel`,
`document chain-reschedule` and `document approvals-overdue`
manage and chase open chains.

Draft revisions carry ordered sections: `document section-add`,
`document section-remove`, `document section-copy` and
`document sections` edit and read them while the revision is
a draft, and they freeze once approval starts.
`document diff` and `document diff-summary` compare two
revisions section by section before sign-off.
`document cadence`, `document approval-latency`,
`document owner-portfolio`, `document kind-mix` and
`document unapproved` judge the library.
`document approval-workload`, `document approval-aging` and
`document approval-summary` report pending steps per
assignee, ageing past due, rejection share and cycle days.

## Certifications, training, authorizations

`certification record` stores an external credential with issuer
and expiry; `certification revoke`, `certification list`,
`certification expiring` and `certification coverage` manage its
lifecycle. `certification issuers`, `certification titles`,
`certification portfolios`, `certification validity` and
`certification revocations` judge the credential book.
`training record`, `training list` and
`training summary` track courses and hours per technician;
`training providers`, `training courses`, `training recency`,
`training certificate-gaps` and `training concentration`
judge whether training lands.

`authorization grant` authorizes a technician for one procedure
until an expiry date. Once any authorization exists for a
procedure, assignment requires a current active one: expired,
suspended and revoked authorizations block the job.
`authorization status`, `authorization matrix` and
`authorization gaps` maintain and report the matrix, including
procedures nobody is authorized for.

## Complaints and root-cause taxonomy

`complaint receive` records a complaint with a severity-driven
response deadline; `complaint acknowledge`,
`complaint investigate`, `complaint respond`, `complaint close`
and `complaint reject` walk it to an outcome, while
`complaint list`, `complaint show`, `complaint events`,
`complaint ageing` and `complaint summary` report the register.
Once investigation is under way, `complaint classify` names the
root cause from the closed taxonomy (`complaint taxonomy` lists
every category and subcategory; classification before
investigation, or of a rejected complaint, is refused).
`complaint classification` shows one classification,
`complaint unclassified` queues complaints still missing one,
and `complaint trend` plus `complaint taxonomy-summary` trend
causes by receipt month and category for management review.
Complaint analytics judge handling: `complaint pace`,
`complaint owners`, `complaint repeats`, `complaint channels`,
`complaint satisfaction`, `complaint breach-queue` and
`complaint category-pace`.

## Method validation

`method-validation create` opens a validation plan for a method,
optionally linked to a procedure. Acceptance criteria are stated
before evidence exists with `method-validation add-criterion`
(max bias, max RSD, min recovery, max uncertainty) and freeze
once results arrive; `method-validation criteria` lists them.
`method-validation record-result` records observed values and
`method-validation results` shows them. The verdict is computed,
never typed: `method-validation verdicts` judges each criterion
by its latest result and `method-validation verdict` rolls that
up to pass, fail or incomplete. `method-validation approve` is
refused unless every criterion passes; `method-validation reject`
records a negative conclusion instead. `method-validation list`,
`method-validation show` and `method-validation summary` report
the register, including overdue open validations.

Uncertainty studies validate a method's uncertainty claim
itself. `method-validation study-create` freezes the criteria
first — target uncertainty, bias cap, RSD cap and the minimum
observation count — and `method-validation study-observe`
records replicate estimates against them, listed by
`method-validation study-observations`. The computed verdict in
`method-validation study-assessment` requires every observation
at or under target, not just a good mean. When enough data
exists, `method-validation study-submit` hands the study to
review and `method-validation study-signoff` approves or
rejects it; the owner cannot sign off their own study, and
approval is refused on a failing verdict.
`method-validation studies` and
`method-validation study-summary` report the register.
