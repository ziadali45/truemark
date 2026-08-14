# Operator handbook

Day-to-day procedures for collections, the audit programme and
consumables (chapter 1), for scheduling, competency cover,
certificate lookup and uncertainty review (chapter 2), for
breach forecasting, workload balancing and equipment replacement
(chapter 3), for finding recurrence, record disposition and
invoice disputes (chapter 4), for transfer pricing,
uncertainty studies and backup verification (chapter 5), and
for budget improvement, guarded lookup and intercomparisons
(chapter 6), and for validity export, audit readiness, customer
onboarding and equipment history analytics (chapter 7), for
payment plans, skill gaps and document depth (chapter 8),
for data quality and capacity what-if (chapter 9), and for
accreditation readiness, onboarding analytics, remediation
queues and rival capacity plans (chapter 10). Every command
named here exists in the CLI; a test pins the handbook to
the real command surface.

## Collections: promises and credit holds

Record a customer's commitment with `invoice promise`, and read
the trail with `invoice promises`. If the customer needs more
time, move the promise with `invoice promise-renegotiate`
instead of cancelling it: a promise may move at most three
times, and never more than 60 days past the date originally
promised. Every move needs a reason and stays visible in
`invoice promise-history`. While a promise is pending and in
date, escalation pauses; a broken promise resumes it.

Dunning escalates through `invoice remind` levels 1 to 4, with
`invoice dunning-schedule` showing when each level falls due
and `invoice dunning-effectiveness` reporting response by
level. Level 4 holds new work. Run `invoice credit-hold-sweep`
daily: it places a credit hold on every customer with an
issued invoice at least 60 days past due, a level-4 reminder
recorded, a balance still owing and no promise in date, and it
releases level-4 holds whose invoices no longer qualify.
While a hold is active, `job create` for that customer's
instruments is refused.

Place a hold by hand with `customer credit-hold` (optionally
naming the invoice behind it), read the history with
`customer credit-holds`, and release with
`customer credit-hold-release`. Releasing while an invoice
still qualifies at level 4 is refused unless the release is
forced; a forced release is recorded with its reason, so use
it only for a decision someone senior has taken. Manual holds
are never released by the sweep.

## Audit programme scheduling

Plan the year by risk with `internal-audit plan-entry`.
Turn each planned date into a real audit with
`internal-audit programme-schedule`, or attach an audit that
already exists with `internal-audit programme-link` — its
scope must name the programme area. A date already scheduled
cannot be scheduled twice; cancelling the linked audit frees
the date for a replacement. Read each date's status and
conclusion back with `internal-audit programme-outcomes`, then
run `internal-audit programme-sync` so the entry status
matches: scheduled once any date is linked, completed when
every date's audit has completed. `internal-audit coverage`
counts a linked completed audit once, alongside audits planned
outside the programme whose scope names the area.

## Consumables and reordering

Create items with `consumable create`, inspect one with
`consumable show`, and read its ledger with
`consumable movements` (filter by kind when chasing one type
of movement). `consumable stock` values what is on the shelf,
`consumable low-stock` lists items at or below reorder level,
and `consumable expiring` lists lots nearing expiry. Run
`consumable reorder` weekly: it projects the recent issue
rate forward and flags items that are low now or would run
out inside the supplier lead time, with a suggested quantity
and its estimated cost at the last receipt price. Adjust the
window and lead time to the supplier when they differ from
the defaults.

## Chapter 2: scheduling, cover, lookup and uncertainty

Start the week with `schedule optimise`: each technician's open
queue as estimated minutes and weeks of their own capacity. A
queue several weeks deep beside an idle colleague is a scheduling
problem, not a staffing one. `schedule moves` names the
latest-promised jobs worth moving to a competent colleague, and
only where the move actually reduces the deepest backlog; move
those first, then re-read `schedule workload` to confirm the
queues levelled. Clear `schedule unassigned` daily, most urgent
promise first, using the suggested technician unless the
competency gate says otherwise. Keep `schedule risk` and
`schedule escalation` for promised-date pressure: risk looks
forward, escalation names what is already late.

Competency cover is planned, not discovered. `competency cliffs`
shows the date each instrument type drops below two competent
technicians and below one; anything dropping below one inside a
quarter needs a training plan now, not a reminder later.
`competency renewals` ranks expiries with sole holders first —
a sole holder lapsing closes that service line — and
`competency gaps` confirms where cover is already thin today.
Record every assessment with `competency record` before the old
one expires; a renewal recorded late leaves a gap the matrix
will show honestly.

When a customer asks whether a certificate is genuine, check the
printed code with `certificate verify`. If they only have the
number, `certificate public-lookup` answers with public-safe
fields: result, dates, status and the verdict — in force, past
due, superseded (with the current number) or void. A burst of
unknown codes in the check log raises the forgery signal on the
lookup; treat that as a quality event, not a curiosity, and
review `certificate verification-summary` the same day.

For uncertainty review, `report budget-sensitivity` ranks a
procedure budget's components by variance share. Improve the
dominant component first: halving a component with a small share
barely moves the expanded uncertainty, and the report shows the
halved figure per component so the review can see that before
spending effort. If no single component dominates, the budget is
balanced and further reduction means a better standard or a
different method, not more repetitions.

## Chapter 3: breach forecasting, balancing and replacement

A promise is breached long before the promised date: the queue
decides it. Run `sla breach-projection` every morning. Each open
job is projected from that customer's own turnaround history —
median and p90 of the last 180 days — and its place in the open
queue at the laboratory's recent throughput. Critical means the
median projection already misses the promise: call the customer
that day, not on the promised date. Watch means a typical run
makes it and a slow run does not; those jobs get the experienced
technician and no new work ahead of them. `sla customer-risk`
rolls the same projection up per customer, so the account with
three critical jobs is one conversation, not three surprises.
Freeze the week with `sla forecast-record` every Monday, and
read `sla forecast-accuracy` monthly: if projected breaches are
not becoming actual breaches, the forecast is crying wolf and
the turnaround basis needs a look before anyone trusts it less.

Balancing is a weekly habit, not a rescue. `schedule balance`
tiers every queue idle, balanced, loaded or overloaded in weeks
of that technician's own capacity. When one queue is overloaded
beside a balanced one, `schedule rebalance-suggestions` names
the moves that actually help, with both queues' backlog before
and after. Apply them with
`schedule rebalance-apply-suggested` and a reason, or move a
single job with `schedule rebalance-apply`. The guards refuse
work already in progress, an inactive or not-yet-competent
target, and churn — a move that leaves the target deeper than
the source was. Overriding the churn guard needs a reason
someone senior would sign. `schedule rebalance-moves` is the
audit list: who moved what, when, and why.

Equipment replacement is planned from evidence.
`asset replacement-scores` weighs age against useful life,
maintenance spend and frequency over the last twelve months,
and whether the asset is sitting in maintenance now. A
replace_now asset is failing, not merely old: get the quotation
this quarter. `asset replacement-schedule` projects end-of-life
dates inside the horizon and `asset replacement-budget` prices
them by year at like-for-like cost, which is the number finance
plans against until a quotation replaces it. Record the decision
with `asset replacement-plan` — it freezes the score that
justified it, and only one open plan per asset is allowed, so
the same replacement is never budgeted twice. Approve, defer or
complete it with `asset replacement-plan-transition`; a deferred
plan keeps its frozen score, so next year's review sees why it
was raised and why it waited.

## Chapter 4: recurrence, disposition and disputes

A finding closed once and raised again on the same clause is the
system telling you the corrective action did not hold. Read
`internal-audit finding-recurrence` after every audit: it groups
findings by clause over the look-back window and flags
repeat-after-closure separately, because that repeat is worse
than a fresh failure. `internal-audit clause-history` shows the
full trail for one clause — which audits, which severities, how
long each finding stayed open — and `internal-audit finding-trend`
puts the quarter in context: raised, majors, median days to
close and the open balance at period end. When a clause reaches
escalate or critical, freeze it with
`internal-audit finding-escalate`; watch-level repeats are
refused, so an escalation always means something. Work the
escalation with `internal-audit finding-escalation-transition`
— acknowledge first, close only when the new corrective action
has evidence behind it — and keep
`internal-audit finding-escalations` on the management review
agenda until it closes, with `internal-audit escalation-summary`
showing the load by level and the oldest still-open date. Only one open escalation per clause is
allowed, so the same repeat is never escalated twice.

Disposition is where retention stops being a report.
`retention disposition-queue` names the individual records past
their policy cutoff, oldest first, with records under an active
legal hold flagged rather than hidden; `retention disposition-summary`
counts due, held and executable per record type for the review
meeting. Execute with `retention disposition-execute` per record
type and method — archive, destroy or return. Held records are
skipped and counted, never touched, and an execution with
nothing executable is refused, so every execution row means
records actually left the queue. Read the ledger back with
`retention disposition-executions` and
`retention disposition-lines`: each line is one record, and a
record can be dispositioned only once, however many times the
queue is run. `retention disposition-history` totals what has
actually left by type and method, with held-skipped accumulating
so a queue stalled on the same legal hold is visible. If a held record must go, release the hold first
with its reason; there is no override flag, on purpose.

An invoice dispute freezes the argued part of the balance, not
the whole invoice. Open it with `invoice dispute-open` naming
the category and amount; the disputed total across open disputes
can never exceed the balance still owing, so the same money is
not argued over twice. Answer with `invoice dispute-respond`
before any resolution — the response is the laboratory's
position on record. Resolve with `invoice dispute-resolve`: a
credit outcome issues the credit note and links it to the
dispute, so the money trail reads in one place; rebill and
no-action close the dispute without credit, and rejection says
the claim was refused rather than dropped. A customer who drops
the claim gets `invoice dispute-withdraw`. Watch
`invoice dispute-aging` weekly — a dispute in the 61+ bucket is
a relationship problem, not a billing one — and
`invoice dispute-summary` monthly for how much was disputed
versus credited, and `invoice dispute-categories` for where
disputes come from: a category with a high credit share is one
the laboratory keeps conceding, which is a pricing or process
signal, not a billing one. The full list, filterable by invoice
and status, is `invoice disputes`.

## Chapter 5: transfer pricing, uncertainty studies and backup proof

When one site calibrates for another, the work is not free just
because no customer invoice moves. Agree the price before the
work: `branch tp-rule-create` sets a dated markup and fixed fee
for a route and service kind, and overlapping active windows on
one route are refused, so a charge never has two possible
prices. Read the current rules with `branch tp-rules` and
retire one with `branch tp-rule-deactivate`; charges already
priced keep their snapshot. Issue each inter-branch charge with
`branch tp-charge`, naming the job where there is one — a job
carries only one live charge, so correcting a price means
waiving the old charge with `branch tp-waive` first, never
issuing a second one beside it. Settle with `branch tp-settle`
when the branches agree the money moved, and read the ledger in
`branch tp-charges`. At period end, `branch tp-settlement`
totals issued, settled, waived and outstanding per route, and
`branch tp-nets` nets the two directions of each branch pair
to the single amount one branch still owes the other. Take the
net figure to the branch managers, not the gross flows.

An uncertainty claim is a promise about every future result, so
validate it like one. `method-validation study-create` freezes
the acceptance criteria before any data exists: target
uncertainty, bias cap, RSD cap and how many observations are
enough. Record replicate estimates with
`method-validation study-observe` and read them back in
`method-validation study-observations`. The verdict in
`method-validation study-assessment` is computed, and every
observation must sit at or under target — a good mean hiding
one blown replicate has not validated. When enough data
exists, the owner hands over with
`method-validation study-submit`; sign-off through
`method-validation study-signoff` belongs to someone else,
because the owner cannot sign off their own study, and
approval is refused on a failing verdict however senior the
request. Keep `method-validation studies` and
`method-validation study-summary` on the quality review agenda
until every open study is signed or rejected with its reason.

A backup nobody has restored is a hope, not a control. For
each backup location, `backup verify-schedule-create` names
how often it must be proven and who owns proving it; list them
with `backup verify-schedules` and retire one with
`backup verify-schedule-deactivate`. Record every proof attempt
with `backup drill-record` as passed, failed or partial, and
read the history in `backup drills`. The clock runs from the
last passing drill, so a failed drill never resets it and
buys no extra time. Check `backup verify-due` weekly for what
falls due next, treat `backup verify-overdue` as an alert list
— including schedules never drilled, which are the most
dangerous rows on it — and take `backup verify-summary` to the
operations review. A schedule that keeps failing drills is not
a scheduling problem; the backup itself is broken, and fixing
it comes before the next due date, not after.

## Chapter 6: budget improvement, guarded lookup and intercomparisons

Sensitivity ranking names the component that dominates a
procedure budget; chapter 6 turns that ranking into owned work.
Open the work with `procedure improvement-open`, naming the
component, the owner, the target estimate and the due date.
The baseline estimate, its variance share and the expanded
uncertainty are snapshotted at opening, so later budget edits
cannot quietly move the starting line. Only one open improvement
per procedure and component is allowed: a second plan would let
the first be forgotten behind the newer date. Record progress
with `procedure improvement-progress` whenever the budget
changes; each update re-reads the live component, never a typed
figure. Read one record with `procedure improvement-show`, its
updates in `procedure improvement-updates`, and its position
against baseline and target in `procedure improvement-position`.
Completion through `procedure improvement-complete` is refused
while the live estimate is above target, however good the story
sounds. If the work is no longer worth doing, say so with
`procedure improvement-abandon` and a reason; abandoned work
stays readable. The review agenda is `procedure improvements`
for the register, `procedure improvement-overdue` for open work
past its due date, `procedure improvement-dominant` for open
work ranked by variance share, `procedure improvement-summary`
for status and overdue totals, `procedure improvement-owners`
for concentration by owner, and `procedure improvement-stale`
for open work nobody has updated recently. Work the dominant list first:
shrinking a small component beautifully does not move the
expanded uncertainty anyone reports.

The public certificate lookup is a door strangers can knock on,
so it is rate limited per source. `certificate guarded-lookup`
answers only inside the rolling window; every attempt is logged,
and blocked attempts are recorded without extending the window,
so probing cannot lock out the next honest caller for longer.
A blocked source is told when to retry, never whether the
number exists. Review the pressure in `certificate lookup-sources`,
which ranks sources in the current window by attempts, unknown
numbers and blocked attempts, and read the evidence in
`certificate lookup-attempts`, newest first, filterable by
source and outcome. Unknown numbers matter as much as volume:
a source guessing certificate numbers looks different from a
customer checking their own. When a shared address is blocked
by somebody else's probing, clear that one source with
`certificate lookup-reset`, naming the actor and the reason.
A reset clears the window but keeps the history, and every
reset is listed in `certificate lookup-resets`; a source that
needs resetting every week is a conversation, not a routine.
Replay a past window with the `--now` flag when reviewing an
incident, instead of arguing from memory about what the limit
must have been at the time.

An intercomparison checks this laboratory against others, not
against its own paperwork. Open the round with
`intercomparison open`, freezing the reference value, its
uncertainty and the closing date before the artefact moves.
Each participant reports once with `intercomparison record-result`;
a second result from the same participant is refused, and so
is a result reported after the closing date. Read the register
in `intercomparison list`, one round in `intercomparison show`,
and the reported values in `intercomparison results`. Close
with `intercomparison close` only when at least two participants
have reported, or cancel with `intercomparison cancel` and a
reason; cancelled rounds keep their results on record. The
verdicts in `intercomparison assessment` score each participant
against the reference with the En number: at or under one the
intervals overlap and the result is satisfactory, beyond one
it is unsatisfactory however close the raw values look. Read
`intercomparison summary` for the counts, then go back to the
assessment list, which puts the largest disagreement first.
An unsatisfactory verdict with a tiny stated uncertainty is a
claim problem as much as a measurement problem; fix the claim
or the measurement, and record which one it was. Follow one
laboratory across rounds in `intercomparison participant-history`
before judging a single verdict, chase rounds still open after
their closing date in `intercomparison overdue`, and take
`intercomparison register-summary` to the quality review for
round and verdict totals across the whole register.

## Chapter 7: validity export, readiness, onboarding, history

Partners who mirror certificate validity — a customer portal,
an accreditation spot-check file, a recall mailing list — pull
the whole register with `certificate validity-export`, never by
scraping the single-number lookup. The export carries exactly
the public-safe fields: number, verdict, days to due, result,
issue and due dates, status, and the current number a
superseded certificate resolves to. Void and superseded rows
stay in the export; a mirror that silently drops a void
certificate is worse than no mirror. Filter with `--verdict`
to pull one slice, and always state `--as-of`: an export
without a date cannot be replayed when a partner disputes a
row. The verdict wording is shared with the public lookup, so
an export row and a lookup answer for the same number on the
same date always agree. Before a review, read
`certificate validity-summary` for verdict totals, the 30- and
90-day expiry horizons and the longest past-due age. Work
reminders from `certificate validity-expiring`, which lists
current certificates due inside the window and deliberately
excludes the already-late ones — those belong on the recall
list, not the reminder list. Plan bench workload from
`certificate validity-buckets`, which reports every due band
even when empty, so a missing band never has to be guessed at.
Hand a receiving system `certificate validity-csv` and make it
check the row count it loaded against the count the export
claimed to send; a truncated mirror that loads cleanly is the
failure this leaf exists to catch.

An assessment visit is lost in the weeks before it, so open
the preparation with `readiness open` as soon as the audit
date is known, naming the accrediting body and the owner who
carries it. Opening seeds the standard evidence items; read
them in `readiness items` and work the agenda in
`readiness blockers`, which names only the pending required
items. Complete each item with `readiness complete` and the
evidence an assessor can ask for — a register revision, a
certificate number, a minutes date — never with "done".
Required items cannot be waived; optional ones may, through
`readiness waive` with the reason the assessor will read.
Watch the position in `readiness score`: the percentage
counts required items only, so waiving optional work never
inflates the claim. Close with `readiness close` when the
blockers list is empty; it refuses while required evidence
is pending, so a ready claim always matches the file. If the
visit moves, `readiness cancel` with the reason and keep the
preparation on record. Across visits, `readiness list` shows
the register, `readiness show` one checklist,
`readiness overdue` the open checklists already past their
audit date, `readiness summary` the totals,
`readiness owners` whose preparation load is heaviest, and
`readiness categories` which evidence category keeps
blocking. A category that blocks twice is a system problem,
not a diary problem; fix the system before the next visit.

A won customer is not a ready customer. Start the track with
`onboarding start` when the deal is agreed, naming the owner
and the target date promised to the customer. Steps complete
only in order through `onboarding complete`: intake before
credit, credit before contract, contract before instruments
are registered, so enthusiasm cannot skip the checks that
protect the laboratory. Read the sequence in
`onboarding steps` and the position in `onboarding progress`,
whose next step is the only agenda item for the customer
call. Optional steps may be waived with `onboarding waive`
and the reason; required steps cannot. Finish with
`onboarding finish` only when required steps are done — it
refuses otherwise — and abandon with `onboarding abandon`
when credit fails or the customer walks away, keeping the
notes for a return. Across the register, `onboarding list`
shows every track, `onboarding show` one track,
`onboarding overdue` the tracks past their promised date,
`onboarding summary` the totals including ready-to-finish
tracks that need only the finishing call, and
`onboarding history` every attempt for one customer. Read
the history before restarting a returning customer: the
credit note that stopped the first attempt is the first
question of the second.

An instrument's timeline tells one story; the fleet history
tells whether the interval policy itself is working. Read
one instrument in `instrument history-stats`: jobs,
certificates, pass rate, the mean and longest silence between
calibrations, and the days left before the next due date. A
longest gap far beyond the interval is not a reminder
problem — it is a period the instrument worked unproven, and
the certificates issued from it deserve a second look. Watch
the whole register in `instrument history-fleet`, whose
overdue count and thirty- and ninety-day horizons size the
coming bench load before it arrives. Work the reminder queue
from `instrument history-risk`, soonest first, with overdue
rows leading because their days-to-due is already negative.
Rank the silences in `instrument history-gaps` when an
assessor asks which instruments drifted longest between
calibrations. Judge a period in `instrument history-results`:
indeterminate outcomes are counted beside pass and fail,
never folded into either, because a rising indeterminate
share is an uncertainty problem while a rising fail share is
an equipment problem. Finally, change policy by type, not
by anecdote: `instrument history-types` shows which
instrument type carries the overdue load and the weakest
pass rate, so capacity and intervals move where the
evidence points.

## Chapter 8: payment plans, skill gaps and document depth

An issued invoice a customer cannot settle at once becomes
a schedule, not a promise in a notebook. `payment-plan create`
splits the whole open balance into instalments — remainder
cents ride on the last one, so the schedule always sums to
the balance it replaced — and only one active plan may sit
on an invoice. Work the morning queue from
`payment-plan overdue`, which names the invoice, position
and days late. `payment-plan pay` settles the earliest
pending instalment only and records the money in the
invoice ledger in the same transaction; paying out of order
would rewrite which promise was kept. Move a date with
`payment-plan reschedule` and its reason, or end the plan
with `payment-plan cancel`, keeping paid history intact.
`payment-plan show`, `payment-plan installments` and
`payment-plan list` read the register, `payment-plan progress`
weights progress by money rather than count, and
`payment-plan summary` totals pending and overdue cents
across active plans only.

Skill gaps read demand from active procedures, so start at
`training-plan gaps`: every active technician below the
highest level any procedure demands, largest gap first,
flagged when a plan already exists. `training-plan open`
measures the baseline from current assessments — expired
counts as zero — seeds items sized to the gap, and names a
mentor; one open plan per technician and instrument type.
Complete items in order with evidence through
`training-plan complete`; waive only optional items with
`training-plan waive` and a reason. `training-plan finish`
refuses until required items are done and a fresh
assessment reaches the target, because attendance is an
input and assessed level is the output work is assigned
against. `training-plan cancel` keeps the evidence for a
returning technician. Read `training-plan show`,
`training-plan items`, `training-plan list` and
`training-plan progress` for one plan, chase mentors from
`training-plan overdue`, and take `training-plan summary`
to the quality review: gaps without a plan are demand the
laboratory cannot staff and has not assigned anyone to close.

Document revisions now carry their text. Seed a draft with
`document section-copy` from the previous revision, edit
with `document section-add` and `document section-remove`
while it is still a draft, and read `document sections` in
order; sections freeze once approval starts. Before
sign-off, `document diff` lists the moving sections between
two revisions and `document diff-summary` totals added,
removed, changed and unchanged with word movement, so a
one-line tolerance edit never looks like a rewritten
method. Chain depth reads from `document approval-workload`
(pending steps per assignee, overdue first),
`document approval-aging` (pending steps by days past due)
and `document approval-summary`, which pairs rejection
share with mean cycle days over decided chains only —
a fast chain that rejects everything is authors learning
the standard at the approver's desk.


## Chapter 9: data quality and capacity what-if

The register itself is now measured. `data-quality catalog`
lists the sixteen checks a rule may bind — missing emails
and addresses, overdue and never-calibrated instruments,
stale, unassigned and past-promised jobs, overdue invoices,
expired and expiring standards, technician gaps — and
`data-quality rule-pack` installs the starter eleven at
severities that match the harm, skipping anything already
present so a tuned register keeps its tuning. Bind your own
with `data-quality rule-create`, preview before storing
anything with `data-quality preview`, and retune severity or
threshold with `data-quality rule-retune` as the laboratory
learns what noise looks like. `data-quality evaluate` runs
every active rule as of a date and stores the run with its
findings, worst first in `data-quality findings`; work them
from the snapshot — `data-quality acknowledge` to claim,
`data-quality resolve` when the data is fixed,
`data-quality waive` with a reason when the defect is
accepted. A known defect with an end date is a suppression,
not a waiver: `data-quality suppress` names the entity, the
reason and the until date, evaluation skips it and counts
what it stepped over, and `data-quality suppression-lift`
ends it early when the parts arrive. Read the shape of the
problem from `data-quality summary`, `data-quality severity`
and `data-quality entities`, judge the rules themselves
from `data-quality effectiveness` — a rule that never fires
is either guarding well or measuring nothing — and watch
the count move in `data-quality trend`.

Capacity scenarios answer inverse questions now. Against a
stored scenario, `capacity breakeven` finds the highest
demand multiplier with no breach week, `capacity
required-minutes` the uniform extra minutes a week that
clear every breach (with the full-time-equivalent reading),
and `capacity demand-cut` the demand reduction that does
the same from the other side; `capacity levers` prices the
single-lever alternatives — one more technician, a tenth
more available time, a fifth less demand — against the base
so the cheapest clearance is visible before anyone commits.
A lever bundle worth deciding on is saved with `capacity
plan-create`, re-simulated with `capacity plan-evaluate`,
ranked against its rivals in `capacity plan-compare`, and
closed with `capacity plan-adopt` or `capacity plan-discard`
and a note, so the decision and the numbers that justified
it stay on record together. Plans never change the scenario
they measure: adopting one records intent, and the roster,
hiring or overtime change that follows is made where those
records live.


## Chapter 10: readiness, funnel, remediation and rival plans

Accreditation readiness is rehearsed before the assessor
arrives, not during. `scope expiry` lists active claims by
time left, soonest first, with open-ended scopes last — an
assessor asks why a claim has no end date, so they stay
visible. `scope gaps` answers the customer-shaped question:
over the interval a customer wants, where does accredited
coverage have holes? Touching ranges leave no gap, but a
hole is a range the laboratory must not claim across,
however good the neighbouring CMC looks. `scope coverage`
shows the standing claim per parameter beside the suspended
and withdrawn counts, because a parameter whose only scope
was suspended is a different conversation from one never
accredited. `scope cmc-profile` reads the promised CMC at
the low, middle and high ends; a relative-ppm scope promises
almost nothing near zero, and the three points expose a CMC
table copied from a neighbouring range. `scope scorecard`
judges every scope ready, at-risk or not-ready with reasons,
and `scope readiness-totals` is the headline for the quality
review. Not-ready means the claim cannot stand today;
at-risk means it stands but the next visit will probe it.
`scope branch-coverage` shows the standing claim per branch
with unscoped claims named UNSCOPED, and
`scope body-coverage` groups claims by accrediting body,
because renewal is negotiated per body.
`scope assessment-cadence` reads the gaps between
assessments, so a scope that was regular and stopped reads
differently from one that was always sporadic.
`scope renewal-plan` counts evidence, audit, application
and assessment dates back from validity end.
`scope assessment-outcomes` shows whether assessments
mostly confirm or collect reductions.
`scope certificates` groups scopes by certificate, since
one expiry takes every scope printed on it.
`scope assessor-history` reads the pattern per assessor,
so a body that keeps reducing scope, or whose follow-up
dates keep passing, is managed before the next cycle.
`scope validity-timeline` buckets expiries by quarter,
so a renewal cluster is planned as one negotiation.
`scope parameter-depth` weighs coverage, naming parameters
carried by a single scope.
`scope claim-risk` ranks every scope on one risk score
with its drivers named.

Onboarding analytics reads the funnel, not the anecdote.
`onboarding funnel` counts a track as reaching a step only
when every earlier step settled, so intake problems do not
masquerade as contract problems. `onboarding cycle-times`
gives median days to active and whether target dates are
honest; on-target reads active tracks only, because an
abandoned track is a lost customer, not a late promise.
`onboarding owners` ranks live load with overdue first, and
`onboarding stalled` names tracks gone quiet since their
last settled step — a track opened a month ago with intake
pending is stalled however recent its target looks.
`onboarding cohorts` groups by starting month, with
activation share over finished tracks so last month is not
punished for customers mid-flight, and
`onboarding step-durations` shows where the calendar goes
once a step becomes the next step.
`onboarding bottleneck` names the step where tracks wait
longest or stop, and `onboarding forecast` expects
activations from live tracks at the median pace, ready
tracks first. `onboarding owner-forecast` splits that
expectation per owner and names concentration risk.
`onboarding cohort-quality` judges cohorts on pace and
waiver load beside activation rate.
`onboarding waivers` names steps required in name only.
`onboarding owner-honesty` judges promised targets
against finished tracks per owner.
`onboarding recovery-queue` combines lateness, silence
and remaining required work into the Monday call list,
with the concrete next move named per track.
`onboarding abandonment` shows where lost tracks stopped
and how long they waited before leaving.
`onboarding target-calibration` judges the promised
length itself against median actuals.
`onboarding waiting-age` weighs waiting tracks by time,
not just count.
`onboarding target-slack` buckets finished tracks by
signed days against the promised date.

Data-quality findings are worked from a queue, not a pile.
`data-quality queue` scores severity plus ageing — one point
per week, capped, so an old low finding can outrank a fresh
medium but never a fresh critical — and claimed work scores
slightly ahead, because finishing started work beats
starting more. `data-quality queue-summary` names the top
entity kind and rule. Claim or close a filtered slice with
`data-quality bulk-acknowledge` and
`data-quality bulk-resolve`; each finding passes the same
guard as the single-finding leaves and keeps its own audit
entry. Waiving in bulk is not offered: accepting a defect
is a per-finding decision with its own reason.
`data-quality recurring` shows the same rule and entity run
after run — the fix is not landing — and
`data-quality ageing` bands open findings by age, where the
over-180-days band is a defect accepted in effect without
the waiver paperwork. `data-quality suppression-outlook`
lists suppressions expiring soon or expired unlifted, and
`data-quality suppressions-by-rule` shows which checks get
stepped over most; a rule carrying many long suppressions
belongs in a severity review, not a pile of exceptions.
`data-quality rule-tuning` gives each rule a keep, retune,
escalate or review verdict from yield and suppression load.
`data-quality remediation-sla` judges open findings
against severity response targets.
`data-quality entity-offenders` groups findings by the
record tripping them, so one fix clears the pile.
`data-quality run-trend` deltas findings run over run.
`data-quality resolver-workload` shows who carries
remediation and how they close it, with unclaimed
findings named as their own row.
`data-quality closure-velocity` separates a fixing week
from a week closed by acceptance.
`data-quality rule-age` names the rule whose open
findings rot longest.
`data-quality severity-mix` shows the open share inside
each severity, worst first.

Capacity plans are argued side by side.
`capacity scenario-compare` simulates two scenarios on the same weekly
model and names the winner on coping, not size: a plan that
clears every week beats one that does not, whatever its
demand assumption. `capacity scenario-weeks` aligns the
backlog paths, because two plans can end equal by very
different roads. `capacity scenario-ranking` ranks every
saved scenario, clearing first, and `capacity portfolio`
is the planning-review headline. A ranking is only as honest
as the demand source behind it, so read it beside the
scenario's own assumptions before committing people or
overtime to the winner. `capacity plan-effectiveness`
prices saved plans by backlog cleared per extra minute, so
the cheaper sufficient plan wins the argument.
`capacity winner-flip` sweeps demand from half to triple
and names where the winning scenario changes.
`capacity plan-portfolio` names the cheapest clearing
plan per scenario, or that none exists.
`capacity headroom` bisects how much demand growth each
scenario absorbs before the first breach week.
`capacity peak-weeks` separates a rostering peak from a
backlog still rising at the horizon.
`capacity slack` prices the other side: bought capacity
sitting idle week after week.
`capacity lever-dependence` removes one lever at a time,
so a plan sold as a hire is not quietly overtime.
`capacity backlog-ageing` integrates backlog over weeks,
so a queue that never clears outranks a spike.
`capacity utilisation-stability` separates a plan that
runs flat from one that lurches between idle and hot.

## Chapter 11: analytics across the registers

Every register in Truemark now carries an analytics view
that judges the system, not the row. The pattern is the
same everywhere: counts beside a verdict, so the review
meeting starts from the rows that need a decision.

Complaints are read for pace and pattern. `complaint pace`
judges acknowledgement and response against the deadline
promised at receipt, per severity. `complaint owners`
names unassigned and overdue queues first.
`complaint repeats` separates one bad week from a
relationship that keeps generating complaints, and
`complaint channels` shows whether audit-raised cases
wait longest. `complaint satisfaction` counts unscored
closures beside the mean, `complaint breach-queue` is
the short list that changes today, and
`complaint category-pace` points slow categories at
operations rather than at the complaints desk.

Consumables are read for waste and drift.
`consumable movement-mix` exposes corrections rivalling
usage, `consumable waste` weighs expiry and write-downs
against receipts, and `consumable dead-stock` names
units nobody issues. `consumable price-drift` compares
first and latest receipt cost per item, and
`consumable job-use` shows issued units never charged
to a job, which flatter job margins.

Contracts are read as a book. `contract renewal-pipeline`
dates the annual value expiring inside a window,
`contract concentration` shows how much of the book one
customer carries, and `contract interval-mix` exposes a
drift to annual-only visits. `contract due-load` turns
item intervals into visit months to staff, and
`contract dormant` names sold cover that never
generates a visit.

Documents are read for cadence. `document cadence`
separates churning procedures from forgotten ones,
`document approval-latency` names approvers whose drafts
wait for a diary, and `document owner-portfolio` counts
reviews landing in one quarter. `document kind-mix`
shows where writing effort goes, and
`document unapproved` lists active documents staff
cannot yet work from.

People are read for depth. `competency levels` shows
whether senior cover is broad or one person deep,
`competency assessors` names whose judgement the matrix
rests on, `competency expiry-wave` sizes the
reassessment programme by quarter, and
`competency progression` counts level gains per
technician. `certification issuers` and
`certification titles` expose dependence on one body
and single-holder qualifications;
`certification portfolios`, `certification validity`
and `certification revocations` complete the credential
picture. `training providers`, `training courses`,
`training recency`, `training certificate-gaps` and
`training concentration` judge whether training lands
or merely records attendance.

Audits, branches and credit close the loop.
`internal-audit closure-pace` separates severities that
close from severities that linger,
`internal-audit auditors` reads finding yield per lead,
`internal-audit evidence-quality` counts findings an
assessor could not retrace, `internal-audit scope-load`
names stale coverage, and `internal-audit ageing-bands`
shows a closure system that stopped. `branch route-pace`,
`branch flow`, `branch condition`, `branch entity-mix`
and `branch dispatchers` read movement between sites:
late lanes, one-way branches, damage rates and missing
shipments with a name attached. `customer hold-duration`,
`customer repeat-holds`, `customer hold-placers`,
`customer active-holds` and `customer hold-releases`
ask whether credit holds work, or merely accumulate.
