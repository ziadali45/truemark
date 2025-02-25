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

## Reporting

`branch summary` shows one site's jobs, standards, technicians
and overdue work. `branch consolidation` rolls every branch up
into one table, including an UNSCOPED row for records that do
not belong to any site yet.
