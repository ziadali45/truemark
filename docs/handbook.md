# Operator handbook

Day-to-day procedures for collections, the audit programme and
consumables. Every command named here exists in the CLI; a test
pins the handbook to the real command surface.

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
