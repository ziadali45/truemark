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
