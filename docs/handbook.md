# Operator handbook

Day-to-day procedures for collections, the audit programme and
consumables (chapter 1), and for scheduling, competency cover,
certificate lookup and uncertainty review (chapter 2). Every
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
