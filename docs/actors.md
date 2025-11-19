# Actors, roles and segregation of duties

Every mutation already required a named `--actor` for the audit
trail. The actor registry turns that attribution into an enforced
control, opt-in:

```sh
truemark actor register --actor alice --code alice --name "Alice" --role admin
truemark actor register --actor alice --code bob --name "Bob" --role technician
truemark actor register --actor alice --code carol --name "Carol" --role reviewer
truemark actor list
```

## How enforcement works

- While the registry is empty, any named actor may mutate — the
  single-operator mode existing databases keep working in.
- The first registered actor must be an `admin`. From that moment,
  every mutation must come from a registered, active actor;
  unregistered or deactivated actors are refused at the one choke
  point all mutations pass through. The registry rule itself lives
  in the actors module and reaches that choke point as a callback
  it registers with the store, so the persistence layer holds no
  actor-table query; a caller who never imported the actors module
  still gets enforcement, because the first mutation loads and
  registers the callback before checking.
- Roles: `admin`, `technician`, `reviewer`, `auditor`. Actor
  administration (register, activate, deactivate, segregation
  setting) needs an admin. The last active admin cannot be
  deactivated.
- Issuing a certificate needs a `reviewer` or `admin`.

## Segregation of duties

```sh
truemark actor segregation --actor alice --state on
truemark actor segregation --actor alice
```

With segregation on, the certificate issuer must differ from the
job's technician. Identity is the shared code: actor `alice` and a
technician with code `alice` are the same person, so keep codes
aligned between the technician register and the actor registry.

## Audit queries

```sh
truemark audit --by alice --action job.completed
truemark audit --entity-type job --entity-id 1 --limit 50 --offset 50
truemark audit --from 2026-12-01 --to 2026-12-31
```

Entries are newest first and page with `--limit`/`--offset`.

## Trust boundary

This is an accountability control, not authentication. There are no
passwords: anyone who can run the CLI against the database file can
claim any registered actor code, and anyone who can write the file
directly can bypass every rule here. Protect the file with operating
system permissions (it is created `0600`) and treat the registry as
protection against accidents and casual misuse, with the audit trail
as the record.
