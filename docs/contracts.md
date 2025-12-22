# Service contracts

A service contract covers a customer's instruments at a fixed
interval and price per visit. Contracts move `draft -> active`, may
be `suspended` and resumed, and end `expired` or `cancelled`.

```sh
truemark --db lab.db contract create --actor alice --code CON-1 \
  --customer 1 --title "Annual cover" \
  --starts-on 2026-01-01 --ends-on 2027-12-31
truemark --db lab.db contract add-item --actor alice --id 1 \
  --instrument 3 --procedure 2 --interval-months 6 \
  --next-due-on 2026-07-01
truemark --db lab.db contract activate --actor alice --id 1
truemark --db lab.db contract due --as-of 2026-07-15
truemark --db lab.db contract generate --actor alice --as-of 2026-07-15
truemark --db lab.db contract expire --actor alice --as-of 2028-01-15
```

Rules:

- A contract cannot activate with no covered instruments.
- Covered instruments must belong to the contract customer; a
  procedure must be active and match the instrument type. The visit
  price defaults to the procedure list price and is snapshotted on
  the item.
- `contract due` lists active items whose next due date has arrived
  within the contract period, with days overdue.
- `contract generate` creates one job per due item, coded
  `<contract>-<item>-<due YYYYMM>`, priced from the item, with the
  procedure template applied. The item then advances by whole
  intervals past the generation date, so re-running cannot duplicate
  work.
- `contract expire` expires active or suspended contracts past
  their end date.
- `contract escalation-create` records a price escalation clause
  (index name, percent, optional cap, effective date inside the
  contract term). `contract escalation-preview` shows every price
  the clause would move in a price list without changing it; the
  cap collars the percent in both directions.
  `contract escalation-apply` escalates a draft price list once
  per clause, snapshotting each moved price for audit; active
  lists never move in place. `contract escalation-list` lists
  clauses and `contract escalation-retire` retires one.
