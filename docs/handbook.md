# Operator handbook

Day-to-day procedures for collections, the audit programme and
consumables (chapter 1), for scheduling, competency cover,
certificate lookup and uncertainty review (chapter 2), for
breach forecasting, workload balancing and equipment replacement
(chapter 3), for finding recurrence, record disposition and
invoice disputes (chapter 4), and for transfer pricing,
uncertainty studies and backup verification (chapter 5). Every
command named here exists in the CLI; a test pins the handbook
to the real command surface.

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
