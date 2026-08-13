# Multi-branch laboratories

A laboratory group can run several sites from one database.
Branches are optional: technicians, reference standards and jobs
without a branch stay unscoped and behave exactly as before.

## Branch registry

`branch create` registers a site with a code, name, city and
timezone. `branch list`, `branch show`, `branch activate` and
`branch deactivate` manage the registry. A branch with open jobs
cannot be deactivated until those jobs finish or move.

## Scoping

`branch assign-technician`, `branch assign-standard` and
`branch assign-job` scope records to a site. A job cannot be
assigned to a branch that differs from its technician's or its
reference standard's branch, which keeps custody and scheduling
honest across sites.

## Inter-branch transfers

`transfer dispatch` sends a reference standard or a customer
instrument to another branch with an expected arrival date.
While a transfer is in transit the standard cannot be reassigned.
`transfer receive` records arrival and condition; receiving a
standard moves its branch, and receiving an instrument writes a
custody transfer event at the destination branch code.
`transfer cancel` stops an in-transit transfer, `transfer list`
and `transfer show` inspect them, and `branch overdue-transfers`
lists shipments that have been travelling too long.

## Transfer pricing

When one site calibrates for another, the performing branch
charges the owning branch. `branch tp-rule-create` sets a dated
markup (basis points) plus fixed fee for a route and service
kind; overlapping active windows on one route are refused, and
`branch tp-rule-deactivate` retires a rule without touching
charges already priced under it. `branch tp-rules` lists the
rules. `branch tp-charge` issues a charge at base plus markup
and fee under the rule in force that day, optionally naming the
job — a job carries only one live charge, so re-pricing means
waiving first with `branch tp-waive`. `branch tp-settle` marks
a charge settled between the branches and `branch tp-charges`
lists the ledger. At period end `branch tp-settlement` totals
issued, settled, waived and outstanding money per route, and
`branch tp-nets` nets the two directions of each branch pair
to the single amount one branch still owes the other.

## Reporting

`branch summary` shows one site's jobs, standards, technicians
and overdue work. `branch consolidation` rolls every branch up
into one table, including an UNSCOPED row for records that do
not belong to any site yet.

Transfer analytics read movement between sites:
`branch route-pace` judges each lane against its own
expected dates, `branch flow` names branches that only
send or only receive, `branch condition` turns receipt
damage into a rate per lane, `branch entity-mix`
separates standards from instruments, and
`branch dispatchers` names whose shipments are missing.
