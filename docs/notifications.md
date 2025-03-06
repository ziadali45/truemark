# Customer notifications

Notifications are queued and exported, never sent directly.
Generation builds an audited batch; export renders it for the
channel the laboratory actually uses (email tool, letter run,
customer portal upload).

## Generators

- `notification generate-due` queues one reminder per instrument
  due inside the horizon, addressed to the customer's email.
- `notification generate-certificates` queues a certificate-ready
  notice for each current certificate issued in the window.
- `notification generate-overdue` queues one escalation digest
  per customer with jobs past their promised date, worst first
  inside each digest.

Every notice carries a stable dedupe key (entity plus relevant
date), so re-running a generator queues nothing twice; the
result reports queued and skipped-duplicate counts.

## Export and acknowledgement

`notification list` shows batches, `notification notices` the
notices in one batch, and `notification counts` the status
breakdown. `notification export` renders queued notices as
`csv`, `json` or `text` and marks the batch exported in the
same transaction, so an exported batch cannot be re-exported
as if it were new. `notification acknowledge` records that one
notice was handled, with its date, in the audit trail.
