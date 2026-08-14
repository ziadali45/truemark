# Planning, capacity and commercial control

This guide covers the command groups that plan future work and
price it: demand forecasting, the technician roster, versioned
price lists, accreditation scope, equipment assets, interval
reviews, complaints and the metrics surface. Every mutation
requires `--actor`; every leaf accepts `--json`.

## Demand forecasting

`forecast generate` counts jobs received per active procedure in
each of the last complete calendar months, takes the mean as
expected monthly demand, bands it by the observed spread and
nudges later months by the linear trend. Expected minutes
multiply expected jobs by the procedure's estimated duration,
which is the number capacity planning consumes.

- `forecast generate` — draft a forecast for a horizon
- `forecast list` — list forecasts, filterable by status
- `forecast show` — show one forecast
- `forecast lines` — expected jobs and minutes by procedure and period
- `forecast periods` — expected demand rolled up by period
- `forecast summary` — forecast totals
- `forecast approve` — approve a draft, superseding the previous approval
- `forecast accuracy` — bias, mean absolute error and band coverage
- `forecast accuracy-lines` — scored lines for complete periods only
- `forecast scenario-create` — define a capacity scenario
- `forecast scenarios` — list capacity scenarios
- `forecast scenario` — show one capacity scenario
- `forecast simulate` — run a scenario and save weekly results
- `forecast runs` — saved simulation runs
- `forecast run-weeks` — weekly demand, availability and backlog
- `forecast compare-runs` — compare two saved runs with a verdict
- `forecast sensitivity` — demand-multiplier sensitivity table

Capacity scenarios simulate weekly demand minutes against
rostered availability (holidays and approved leave excluded),
carrying backlog forward week to week; runs are saved so two
scenarios can be compared, and the sensitivity table varies the
demand multiplier without saving anything.

Only complete periods are scored for accuracy: a period still
running would always look like an under-forecast. Error is
signed, so systematic bias is visible separately from absolute
error, and coverage reports how often the actual landed inside
the low/high band the forecast published.

## Roster, holidays and leave

Availability is derived, never stored: a technician is available
on a day when it is a business day, not a lab holiday, and no
approved leave covers it. Requested leave does not block work
until approved, and leave cannot be approved by its requester.

- `roster holiday` — record a lab holiday
- `roster holidays` — list lab holidays, optionally by year
- `roster leave-request` — request technician leave
- `roster leave-list` — list leave by technician or status
- `roster leave-decide` — approve, reject or cancel requested leave
- `roster availability` — one technician's availability and reason
- `roster available` — technicians available on a day
- `roster minutes` — weekly capacity prorated over available days

Overlapping requested or approved leave for one technician is
refused, so the roster never double-books an absence.

## Versioned price lists

A price list is drafted, priced per procedure, then activated
for an effective window. Activating retires any other active
list whose window overlaps, so a date resolves to at most one
list price. Quotations keep snapshotted prices; lists only
price new work, and a date with no active list falls back to
the procedure list price.

- `price-list create` — draft a price list with an effective window
- `price-list list` — list price lists by status
- `price-list show` — show one price list
- `price-list set-price` — price one procedure in a draft list
- `price-list items` — prices in a list
- `price-list changes` — list prices against procedure prices
- `price-list activate` — activate a draft, retiring overlaps
- `price-list retire` — retire a price list
- `price-list resolve` — price for a procedure on a date

Only draft lists can be priced or activated, and an empty list
cannot activate.

## Accreditation scope and CMC

Scope entries record the parameter, range, unit and calibration
and measurement capability the lab is accredited for. A claim
check verifies the scope is active, the value is inside the
range, the scope is in date, and the claimed uncertainty is at
least the CMC. Overlapping active scopes for one parameter,
unit and range are refused, and a suspended assessment
suspends an active scope in the same transaction.

- `scope create` — create an accreditation scope entry
- `scope list` — list scope entries
- `scope show` — show one scope entry
- `scope check` — check a claimed uncertainty against CMC
- `scope status` — change scope status
- `scope assess` — record an assessment
- `scope assessments` — list assessments
- `scope expiry` — scopes by days of validity left
- `scope gaps` — parameters with no active scope
- `scope coverage` — accredited coverage per parameter
- `scope cmc-profile` — CMC shape across one scope's range
- `scope scorecard` — readiness verdict per scope
- `scope readiness-totals` — register-wide readiness counts
- `scope branch-coverage` — coverage held per branch
- `scope body-coverage` — coverage held per accrediting body
- `scope assessment-cadence` — assessment rhythm per scope
- `scope renewal-plan` — renewal tasks before expiry
- `scope assessment-outcomes` — outcome mix across assessments
- `scope certificates` — certificate register for scopes
- `scope assessor-history` — who assessed what, and how often
- `scope validity-timeline` — expiries by quarter
- `scope parameter-depth` — how deep each parameter is held
- `scope claim-risk` — scopes ranked by claim risk

## Equipment assets

Measurement equipment is acquired, tracked through maintenance
and calibration states, and disposed of terminally. Book value
is straight-line depreciation floored at salvage value by
default, and disposal is refused while an asset is in maintenance.
An asset may instead carry a declining-balance
policy (an annual rate in basis points charged monthly on the
balance above salvage); either method lands exactly on salvage
at the end of useful life, in integer cents. Disposal freezes a
write-off row — book value under the policy on the disposal date
and the gain or loss against proceeds — in the same transaction.

- `asset acquire` — acquire an asset
- `asset list` — list assets
- `asset show` — show one asset with book value
- `asset transition` — move an asset between states
- `asset dispose` — dispose of an asset terminally
- `asset events` — asset event history
- `asset register` — asset register summary
- `asset depreciation-set` — set straight-line or declining-balance policy
- `asset depreciation-policy` — show an asset's depreciation policy
- `asset depreciation-schedule` — monthly charge and closing book value
- `asset depreciation-annual` — depreciation charged in a calendar year
- `asset book-values` — book values under each asset's policy
- `asset write-off` — disposal book value and gain/loss
- `asset replacement-scores` — replacement score from age, condition
  and maintenance cost, tiered replace_now to healthy
- `asset replacement-schedule` — assets due inside a horizon,
  like-for-like at acquisition cost
- `asset replacement-budget` — replacement spend by year, cumulative
- `asset replacement-budget-categories` — replacement spend by category
- `asset replacement-plan` — plan a replacement, freezing its score;
  one open plan per asset
- `asset replacement-plans` — list replacement plans by status
- `asset replacement-plan-transition` — approve, defer, complete or
  cancel a plan with the decision recorded

## Interval reviews

Interval advice is frozen into a review before anyone decides:
applying a decision updates the instrument interval and next
due date transactionally, rejecting leaves both untouched, and
a stale review whose advice no longer matches is refused.

- `interval review` — freeze interval advice into a review
- `interval list` — list interval reviews
- `interval decide` — apply or reject a review
- `interval history` — decision history summary

## Complaints

Complaints carry severity response deadlines — critical two
days, major five, minor ten — and move acknowledge,
investigate, respond, close. Closing requires corrective
action, and every transition writes an event and an audit entry.

- `complaint receive` — receive a complaint
- `complaint list` — list complaints
- `complaint show` — show one complaint
- `complaint acknowledge` — acknowledge a complaint
- `complaint investigate` — start investigation
- `complaint respond` — respond with corrective action
- `complaint close` — close, optionally scoring satisfaction
- `complaint reject` — reject before response
- `complaint events` — complaint event history
- `complaint ageing` — ageing against response deadlines
- `complaint summary` — complaint summary for a period
- `complaint classify` — classify the root cause from the taxonomy
- `complaint classification` — show one root-cause classification
- `complaint taxonomy` — root-cause categories and subcategories
- `complaint trend` — root-cause trend by receipt month
- `complaint unclassified` — complaints missing a classification
- `complaint taxonomy-summary` — category totals for a period
- `complaint pace` — acknowledgement and response pace per severity
- `complaint owners` — open queue per owner
- `complaint repeats` — customers who complained more than once
- `complaint channels` — channel mix and pace
- `complaint satisfaction` — closure satisfaction per category
- `complaint breach-queue` — response deadlines near or past
- `complaint category-pace` — volume and closure pace per category

## Metrics and health

Command counters are kept in process and rendered for scraping;
structured logs are JSON lines with sensitive fields redacted.
Health reports page and freelist counts, journal mode, table
and audit-entry counts, and suggests a vacuum when the freelist
exceeds half the database pages.

- `metrics show` — command counters
- `metrics series` — grouped metric series
- `metrics prometheus` — Prometheus text rendering
