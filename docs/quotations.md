# Quotations, payments and credit notes

## Quotations

A quotation prices calibration work before it is booked. Each procedure
carries a list price (`procedure create --price 150.00`, changed with
`procedure price`); a quote line snapshots the price at quoting time, so
later list-price changes never rewrite an issued quote.

```sh
truemark quotation create --actor alice --code Q-1 --customer 1 \
    --issued-on 2026-12-10 --valid-until 2026-12-31
truemark quotation add-line 1 --actor alice --instrument 1 --procedure 1
truemark quotation send 1 --actor alice
truemark quotation accept 1 --actor alice --on 2026-12-12
```

Rules that keep quotes honest:

- Lines can only be added while the quotation is `draft` or `sent`.
- The instrument must belong to the quoted customer, and the procedure's
  instrument type must match the instrument.
- An explicit `--price` on a line overrides the list price; the snapshot
  is what acceptance bills.
- Sending requires at least one line. Acceptance is only possible from
  `sent`, on or before `valid_until`, and creates one job per line coded
  `<quote-code>-<index>`, priced at the snapshot, with the procedure
  template applied where one was quoted — all in one transaction.
- `quotation expire --as-of YYYY-MM-DD` sweeps draft and sent quotations
  past their validity to `expired`. Declined, expired and accepted are
  terminal.

## Payments

Money is integer cents everywhere; the CLI parses decimal amounts
exactly (`--amount 120.50`) and refuses fractional cents.

```sh
truemark invoice pay 1 --actor alice --amount 50.00 \
    --method bank_transfer --on 2026-12-15 --reference TXN-1
truemark invoice balance 1
truemark invoice payments 1
```

- Methods: `bank_transfer`, `card`, `cash`, `cheque`, `other`.
- Partial payments leave the invoice `issued` with the remaining
  balance explicit in `invoice balance`.
- A payment that exactly clears the balance moves an issued invoice to
  `paid` automatically.
- Overpayment is refused: money beyond the balance is not silently
  absorbed. Draft and void invoices accept no payments.
- The manual `invoice transition --to paid` remains for legacy invoices
  settled outside the system.

## Credit notes

```sh
truemark invoice credit-note 1 --actor alice --code CN-1 \
    --amount 20.00 --reason "goodwill" --on 2026-12-16
truemark invoice credit-notes 1
```

A credit note reduces the balance like a payment but records why: the
code is unique, the reason is required, and a credit that clears the
balance also marks the invoice paid. Balance is always
`total - payments - credit notes`, computed from the records, never
stored.
