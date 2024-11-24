# Custody and shipping

Every instrument movement is an append-only custody event: check-in,
transfer, or check-out, with the handler, location, date, and notes.
Current custody is derived from the latest event, so the history and
the present cannot disagree.

## Receiving

```sh
truemark --db lab.db instrument check-in 1 --actor alice --on 2026-12-10 \
  --condition worn --expected-return 2026-12-17 --job 4 \
  --notes "Case scuffed, display intact"
truemark --db lab.db instrument custody 1
truemark --db lab.db instrument history 1
```

Condition is `good`, `worn`, or `damaged`. Damaged requires notes
describing the damage — an undocumented damage note discovered later
helps nobody. Checking in an instrument already in custody is
refused; transfer or check it out first. The optional job must belong
to the instrument, and `--expected-return` records the promised
return date.

## Moving and dispatch

```sh
truemark --db lab.db instrument transfer 1 --actor alice --on 2026-12-12 \
  --location bench-2
truemark --db lab.db instrument check-out 1 --actor alice --on 2026-12-16 \
  --condition good --location customer
truemark --db lab.db instrument overdue --as-of 2026-12-20
```

Transfers keep the promised return date. The overdue list shows
instruments still in custody past that date, with days overdue, so
promises are chased before customers chase the lab.

## Shipping labels

Customer postal addresses are recorded at creation
(`customer create --address ...`) and flow into label data:

```sh
truemark --db lab.db instrument label 1 --job 4 --json
truemark --db lab.db instrument labels --as-of 2026-12-20 --csv
```

`labels` lists completed jobs whose instrument is still in custody —
the ready-to-ship pile — as a table, JSON, or CSV for a label printer
or carrier upload. Checking an instrument out removes it from the
list.
