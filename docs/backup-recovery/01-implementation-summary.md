# Implementation summary

Phase 1 of the engineering plan, increments 1A to 1F, built and run in an
isolated copy of the source (`supabase-dr-lab`) with its own state folder,
catalogue, ports and made-up data. Nothing here has been applied to the
installation people use.

## What it adds

A project can be backed up into a **recovery set** (database, sign-in
accounts, stored files, functions, settings), sealed and signed, kept in a
repository, checked, listed, kept or expired by a schedule, and restored into
a new project that is then compared with what the set says the original held.
The installation's own catalogue is copied with every backup, so a clean
computer with the repository and a recovery kit can rebuild the list of
projects and restore them. The database can additionally have its log stored
about once a minute, and be rebuilt to a chosen moment for checking.

## Files

**New, backend**

| File | What it is |
|---|---|
| `velte/sealing.py` | Keys, the recovery kit, sealing (age) and signing (Ed25519) |
| `velte/repository.py` | Folder and S3 repositories behind one interface; identity, distance, removal rights |
| `velte/backup.py` | Readiness check, consistent snapshot, export, file copy, configuration capture, publish, verify |
| `velte/restore.py` | Preview, isolated destination, database and file restore, safe settings, application checks, reconciliation, report |
| `velte/jobs.py` | Durable jobs: idempotent requests, leases, fencing, retries with backoff, cancellation, events |
| `velte/schedule.py` | Schedules in a named time zone, retention, protection summary, alerts |
| `velte/recoveryweb.py` | The routes of section 4 of the plan, with role and organization checks |
| `velte/recovery.py` | `python manage.py recovery ...`: the operator's command and recovery of the installation |
| `velte/pitr.py` | Point-in-time recovery of the database: log shipping, base backups, window, rebuild |

**New, interface**: `ui/src/lib/recovery.ts`, and in `ui/src/components/project/`:
`backups.tsx`, `backup-sets.tsx`, `backup-restore.tsx`, `backup-schedule.tsx`,
`recovery-job.tsx`, `protection-summary.tsx`.

**New, tests and documents**: `tests/test_recovery.py`, `tests/recovery_lab.py`,
`docs/backup-recovery/`.

**Changed**

| File | Change |
|---|---|
| `velte/store.py` | Eight new tables; five point-in-time columns on the policy table, added to an existing catalogue at start; a deleted project's schedule goes with it |
| `velte/web.py` | Registers the recovery routes; the page token is now required on every request that changes something, not only `POST`; the overview says when the installation is in recovery mode |
| `velte/runtime.py` | `VELTE_PORT_BASE`: where project ports begin (24000 when unset, as before). `GATEWAY_REVISION` is **not** changed, so no gateway is restarted by this work |
| `velte/notices.py` | Backup alerts join the bell |
| `manage.py` | The `recovery` command; the worker runs recovery jobs, the schedule and log shipping beside what it did before, and does none of it in recovery mode |
| `requirements.txt` | Three packages, below |
| `ui/src/lib/api.ts` | `put` |
| `ui/src/components/shell.tsx` | **Backups & Recovery** in the project sidebar |
| `ui/src/components/project/project-view.tsx` | The new view; the Protection line on Project Overview |

## Reused, not copied

- The shared step list and progress summary (`steps.tsx`, `progress-summary.tsx`),
  `usePoll`, `Section`, `Notice`, `Pill`, `ActionButton`, the toast and the
  `api()` helper, as they were on the day the patch was cut.
- `migration.destination` for reaching a project's database, `filecopy` for
  stored files, `runtime.compose`, `service_status`, `project_settings`, the
  project lock, `store.create` and `runtime.remove` for the destination.
- The existing session, role, grant and page-token checks.
- The database image's own tools: `pg_dump`, `pg_restore`, `pg_backup_start`.
  No backup program is added to any container and no image is built.

## New dependencies

| Package | Version | Why |
|---|---|---|
| `pyrage` | 1.4.0 | Sealing sets for a public key (age), so the computer that writes sets need not be able to read them |
| `cryptography` | 46.0.3 | Ed25519 signatures on manifests and index entries |
| `tzdata` | 2026.5 | Time zones for schedules; Windows ships none |

The S3 repository signs its own requests with `requests`, already a
dependency. Nothing was added to `ui/package.json`.

## Catalogue changes

All additions. Tables are created at start if absent: `backup_policies`,
`recovery_sets`, `recovery_jobs`, `recovery_job_events`, `restore_attempts`,
`verification_results`, `restore_previews`, `recovery_audit`. Five columns
(`pitr`, `pitr_base`, `pitr_shipped`, `pitr_covers`, `pitr_problem`) are added
to `backup_policies` on a catalogue that has the table without them. No
existing table or column is altered or removed, so the previous console and
worker run against the same catalogue.

Verified against a SQLite catalogue. The same definitions go through
SQLAlchemy for a PostgreSQL catalogue (`VELTE_CATALOG_URL`): **untested**.

## Switches

| Setting | Effect |
|---|---|
| `VELTE_BACKUPS=off` | The console starts no backup, verification or restore, schedules do not fire and log shipping stops. Existing sets stay listed and readable, and the `recovery` command at the computer still works |
| `VELTE_PORT_BASE` | First project port for this installation. For a recovery host or a second installation on one computer |
| `VELTE_JOB_LEASE_SECONDS`, `VELTE_JOB_BACKOFF_SECONDS` | How long a silent worker keeps a job, and the first wait before a retry |
| `recovery-mode` file in the state folder | Set by `catalogue-restore`, cleared by `finish` |

## Decisions worth knowing

- **Restore only into a new project.** There is no restore over a running
  project anywhere in the code.
- **The reading key is off the computer by default.** A restore from the
  console needs `recovery unlock` first; the page says so.
- **What a restore leaves out**: outgoing mail, outside sign-in providers,
  public addresses, vault secrets, scheduled database tasks, login-role
  passwords. A recovered copy cannot reach real people until someone decides
  it should.
- **Point-in-time recovery is native and database only.** The database image
  has no pgBackRest or wal-g and its access rules refuse replication
  connections, so base backups use `pg_backup_start`/`pg_backup_stop` and the
  log is handed over by `archive_command`. Switching it on needs one restart
  of that project's database. It rebuilds to a moment in a container of its
  own for checking; it does not yet restore that database into a project.
- **Honest wording.** A repository on the same disk is called that. An
  objective is shown as measured only when a restore has been measured.
- **Database object names keep their real `supabase_` names**; only wording
  people read says Velte.

## Known limits

- No copy has left this computer. The S3 repository has only met a local
  stand-in.
- The new screens have no automated browser test of their own.
- Point-in-time recovery has no console controls and no restore-into-project.
- One recovery job at a time per worker process.
- A restore whose worker dies after the database load committed is not
  resumed in the same destination; a new restore makes a new one.
