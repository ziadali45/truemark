# Backup and restore

```sh
truemark --db lab.db backup create --actor alice --output lab-2026-12-25.db
truemark --db lab.db backup verify --file lab-2026-12-25.db
truemark --db lab.db restore --actor alice --from lab-2026-12-25.db --force
```

- A backup is a consistent SQLite database written with the online backup
  API, never a file copy of the live database, so it is safe to take
  while the lab is working. It is created with `0600` permissions and an
  existing file is never overwritten without `--force`.
- Taking a backup is audited in the live database before the snapshot,
  so the backup itself records who took it and when.
- `backup verify` checks SQLite integrity, foreign keys, the expected
  Truemark tables and that the schema version is one this build can
  read. A backup from a newer schema is refused rather than guessed at.
- `restore` verifies the backup before touching anything, copies it
  beside the target, verifies the copy, and renames it over the target
  atomically. Replacing an existing database requires `--force`;
  restoring onto a missing path does not. Stale `-wal`/`-shm` sidecars
  from the replaced database are removed.
- After replacement the restored database is opened, migrated forward if
  it predates this build, and the restore is written to its audit trail.
- A refused restore (garbage file, failed integrity, future schema)
  leaves the target database byte-for-byte untouched and exits `2`; a
  target that exists without `--force` exits `1`.

## Archive search and restore drills

`retention archive-search` finds archive batches across the whole
index by `--query` text (code, record type, note, assessor),
`--status` or `--record-type`. Completed batches get restore
drills: `retention drill-schedule` sets one up with a scope and
due date, `retention drill-complete` records duration, records
checked, `--checksum-verified` and any `--failures` with a
`--failure-detail` — the drill passes only when checksums verified
and nothing failed. `retention drills`, `retention drills-overdue`,
`retention drill-cancel` and `retention drill-summary` (including
completed batches never yet drilled) track them.

## Verification scheduling

A backup nobody has restored is a hope, not a control.
`backup verify-schedule-create` names a backup location, how
often it must be proven and who owns proving it;
`backup verify-schedules` lists the schedules and
`backup verify-schedule-deactivate` retires one.
`backup drill-record` records each proof attempt as passed,
failed or partial, and `backup drills` is the history. The
clock runs from the last passing drill — a failed drill never
resets it — so `backup verify-due` shows every schedule's next
proof date and state, `backup verify-overdue` is the alert
list (including schedules never drilled), and
`backup verify-summary` counts schedules per state.
