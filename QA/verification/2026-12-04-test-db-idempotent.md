# 2026-12-04 — `scripts/dev/test-db.sh` failed when the test port was already served

## Cause

The documented pre-suite command

```
scripts/dev/test-db.sh
```

only asked `pg_ctl -D "$D" status` whether its own data directory was running. If port 55433
was already served by a postmaster started from a *different* data directory (another checkout,
or one left running), that check said "not running", so the script tried to start a second
server. Postgres refuses to bind the port:

```
2026-12-04 12:29:57 NZDT [55624] LOG:  starting PostgreSQL 17.12 (Homebrew) ...
2026-12-04 12:29:57 NZDT [55624] LOG:  could not bind IPv4 address "127.0.0.1": Address already in use
2026-12-04 12:29:57 NZDT [55624] FATAL:  could not create any TCP/IP sockets
pg_ctl: could not start server
```

`set -euo pipefail` then exited 1 — even though `pg_isready` reported the database the suite
needs was accepting connections. The same failure happened at 09:29, 10:18, 10:28 and 10:40 on
2026-12-04, so the test command was unreliable whenever the DB was left running.

## Fix

`scripts/dev/test-db.sh`: probe the port with `pg_isready` before starting anything.

```bash
if ! "$B/pg_isready" -h 127.0.0.1 -p 55433 -q; then
  "$B/pg_ctl" -D "$D" -o "-p 55433 -h 127.0.0.1 -c fsync=off" -l "$D/log.txt" -w start
fi
```

The `CREATE EXTENSION IF NOT EXISTS vector` step still runs, so a server on the port without
the extension is brought up to spec.

## Proof

Before (old body reproduced verbatim):

```
$ bash /tmp/test-db-old.sh; echo "exit:$?"
pg_ctl: could not start server
exit:1
```

After:

```
$ bash scripts/dev/test-db.sh; echo "exit:$?"
NOTICE:  extension "vector" already exists, skipping
test db ready: postgresql://postgres:pw@127.0.0.1:55433/postgres
exit:0
```

The full suite then ran against that database with the AGENTS.md command.
