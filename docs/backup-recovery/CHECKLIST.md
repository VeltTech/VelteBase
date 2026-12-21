# Backup and Disaster Recovery Centre: working checklist

Phase 1 of the execution plan. Everything below was built and run in an isolated
copy (`supabase-dr-lab`), with its own state folder, catalogue, ports (34000 and
up, 35000 and up for the second state folder) and synthetic data. Nothing was
written to the live installation.

Result words used here, and only these: **passed** (run for real against the
lab's own project), **simulated** (the condition was stood in for: a moved
clock, a local stand-in for a service), **untested** (not run), **failed**.

## 1A Recovery sets and local restore: done

- [x] Recovery set format: sealed parts, signed manifest written last, signed index entry
- [x] Consistent snapshot of database and stored files, no write pause
- [x] Restore into a fresh project only, never over the source
- [x] Reconciliation of the copy against what the set says it holds
- [x] Tamper test: every part, the manifest, a missing part, the wrong key

Files: `velte/sealing.py`, `velte/repository.py`, `velte/backup.py`, `velte/restore.py`,
`tests/recovery_lab.py` (new); `velte/runtime.py` (port base from `VELTE_PORT_BASE`).

Tests run: backup of lab project A, restore into fresh project C, independent
comparison and sign-in probe, tamper script. All passed. Label: **local restore
demonstrated** (same host, repository on the same disk).

Risks left open: restore needed two fixes found only by running it for real
(foreign keys on platform tables during load; default API grants wider than the
source's). Both are now covered by the reconciliation step, which is what caught them.

## 1B Durable jobs, API and permissions: done

- [x] Additive catalogue tables: policy, set, job, job event, restore attempt, verification result, restore preview, audit
- [x] Idempotent requests, one active job per project and kind, unique scheduled-run key
- [x] Worker lease and heartbeat, fenced writes, takeover of a dead worker's job
- [x] A worker that lost its job cannot publish; an earlier attempt's published set is adopted, not duplicated
- [x] Bounded retries with backoff, waiting state, cancellation at safe points
- [x] Routes of section 4, role rules, restore preview bound to actor, set, manifest and time
- [x] Audit line per request with the request's ID
- [x] Feature switch `VELTE_BACKUPS=off`

Files: `velte/jobs.py`, `velte/recoveryweb.py` (new); `velte/store.py` (tables, schedule
removed with a deleted project), `velte/web.py` (routes registered, page token required on
every change, recovery flag on the overview), `velte/backup.py` (gather and ship split),
`manage.py` (job loop beside the worker).

Tests run:
- Unit: `tests/test_recovery.py`, 63 tests, passed. Whole suite 304 tests passed (243 before this work, 1 skipped as before).
- Lab exit test (`tools/exit_1b.py backup`), passed: six clicks at once made one job;
  two workers; the worker holding the job was killed during the database export; the
  second worker took over when the lease ran out; one verified set; the open page and a
  reloaded page saw the same history.
- Lab restore through the console API (`tools/exit_1b.py restore`), passed in 34 s:
  wrong name refused, asked twice gave one job, copy reconciled, 9 of 9 application checks.
- A restore asked for while the reading key was off the computer failed at the first step
  with the reason; the API now refuses it before a job is made.

Risks left open:
- A restore whose worker dies during the database load is not resumed inside the same
  destination if the load had already committed: the job fails saying the destination holds
  data, and a new restore makes a new destination. Safe, not automatic.
- The job loop runs one recovery job at a time per worker process. That is the concurrency bound.

## 1C Schedules, repositories, catalogue recovery: done, off-host untested

- [x] Folder repository and S3 repository behind one interface; distance stated (same-disk, local, network-share, off-host)
- [x] Repository identity remembered: an empty or swapped place is refused, not started afresh
- [x] Separate keys for removal, or add-only from this installation
- [x] Sealing for a public key; reading key kept in a recovery kit off the computer by default; unlock and lock for a restore
- [x] Key rotation; earlier sets still open with the earlier kit, or one kit when the earlier one is supplied
- [x] Schedule in a named time zone, next run, one run per local day however many workers, late run said, overdue state, silent-scheduler warning
- [x] Retention: newest set of each of the last N days and weeks that have one; preview; hold; newest good set and sets in use never removed
- [x] Catalogue copy beside the sets after every backup (SQLite online backup)
- [x] Operator command: find sets with only the kit, rebuild the catalogue, recovery mode, reconcile, finish, restore one project
- [ ] Off-host repository on real outside storage: **untested**, none is authorised or available here
- [ ] Catalogue kept in PostgreSQL: row export and import **passed** as a round trip on SQLite; against a PostgreSQL catalogue **untested**

Files: `velte/schedule.py`, `velte/recovery.py` (new); `velte/notices.py` (backup alerts in the bell).

Tests run:
- Unit: schedule, retention, repository, key and catalogue tests in `tests/test_recovery.py`, passed.
  The S3 repository ran against a local stand-in that checks signatures: **simulated** off-host.
  Overdue and late runs used a moved clock: **simulated**.
- Lab (`tools/exit_1c.py protect`), passed: a scheduled run happened by itself (Africa/Johannesburg);
  the repository folder was taken away and the job waited, said why, and finished when it came back;
  the sealing key was taken away and the backup failed with the project reading unprotected.
- Lab (`tools/exit_1c.py recover`), passed: with lab A stopped and a second, empty state folder on
  other ports, the repository and the kit alone listed the project, rebuilt the catalogue (recovery
  mode on, backups refused), reconciled (A reported lost, marked only on apply) and restored A into a
  new project that matched A's recorded state and passed the sign-in and access probe. 39.6 s in all.
  Same computer, same disk: a **same-host** rehearsal.

Risks left open:
- No copy leaves this computer. Until a real off-host repository is configured, loss of the computer loses the sets.
- The recovery kit is a file a person must keep. Lose every copy and no set can be read.
- A clean computer needs Docker, the Velte source and the pinned template before it can restore; the template was copied locally here.

## 1D Point-in-time recovery: done for the database only, same host

- [x] Chosen after looking at what the database image holds: it has no pgBackRest and no wal-g, and its access rules refuse replication connections, so the native route is used: `pg_backup_start`/`pg_backup_stop` around a copy of the data folder, and `archive_command` handing each finished log file to a spool in the project's own volume
- [x] Switching it on writes one settings file and asks for one restart of that project's database (1.3 to 1.6 s measured); nothing else is restarted
- [x] The worker stores waiting log files every 60 s: packed, sealed, with a signed record, and removed from the project only after reading back the same
- [x] Base backups with a signed record; the newest two are kept with the log they need
- [x] A moment is refused before anything is built when it is before the base backup, after the stored log, or needs a log file that is missing (named), untrusted or damaged
- [x] Rebuild to a moment in a throwaway container with no network; counts read; container and volume removed
- [ ] Stored files and settings at that moment: **not covered**. They come from recovery sets only
- [ ] Putting the rebuilt database into a running project: **not built**. The rebuild proves the log; a restore still starts from a recovery set
- [ ] Off-host log storage: **untested**

Files: `velte/pitr.py` (new); `velte/store.py` (five columns on the policy row, added to existing
catalogues at start), `velte/schedule.py` (protection wording), `velte/recovery.py`
(`pitr-status|enable|disable|base|ship|window|rebuild`), `manage.py` (log shipping beside the job loop).

Tests run:
- Unit: 13 tests in `tests/test_recovery.py` (`PointInTime`), passed.
- Lab (`tools/exit_1d.py`), passed, 20 of 20 checks on lab A: rows written before the chosen moment were in
  the rebuilt database and the row written after it was not; a missing middle log file was refused by
  name; a damaged one was refused; left alone, the worker had changes stored within 30 to 69 s.

Risks left open:
- The measured window (about 69 s at worst here) is for the database only and for this computer's disk.
- A database that is busier than this lab's fills the spool faster; if the repository is away the spool
  grows inside the project's volume until it is back. The console says "its log is not being stored".

## 1E Backups & Recovery screens: done

- [x] **Backups & Recovery** in the project sidebar, for every role; viewers get the protection summary only
- [x] Compact **Protection** line on Project Overview
- [x] Overview (protection, reasons, objectives as target beside measured or untested), Backups (search, filter, sort, detail panel with Overview, Steps, Verification, Log), Restore (preview, source and target side by side, space, typed project name), Schedules, Recovery drills (report, download)
- [x] The whole ordered step list from the start, spinner on the active step, status as icon and words, elapsed time, counts, reason and next action on failure, indeterminate bar when the amount is unknown
- [x] Pinned job summary; reconnects to the same job after a reload; says when it is showing saved state; Live toggle
- [x] No style attributes (the content-security policy forbids them); no data, passwords, tokens or signed links in any screen or report
- [x] Keyboard-only walk-through (`tools/keyboard_1e.py`): first run 30 of 35, two real focus faults fixed in
      `backups.tsx` and `backup-sets.tsx`; second run **41 of 41**
- [ ] A screen reader pass: **untested**

Files: `ui/src/lib/recovery.ts`, `ui/src/components/project/backups.tsx`, `backup-sets.tsx`,
`backup-restore.tsx`, `backup-schedule.tsx`, `recovery-job.tsx`, `protection-summary.tsx` (new);
`ui/src/lib/api.ts` (`put`), `ui/src/components/shell.tsx` (sidebar entry),
`ui/src/components/project/project-view.tsx` (the view, and the summary on Overview),
`velte/recoveryweb.py` (how long a restore took, from its report). The shared step list and
progress summary (`steps.tsx`, `progress-summary.tsx`) are used as they are, not copied.

Tests run (see `evidence/exit-1E.md`):
- In a browser against the lab console, passed: backup and restore to a new project from the page;
  reload midway; an upload failure stood in for by a local storage double (**simulated**), three attempts,
  then Retry finishing the same job; verification report on desktop and phone widths; a set whose parts
  were gone shown as failed; pause and resume; lost connection; viewer; both themes; no script or policy errors.
- `npx tsc --noEmit`, lint, `npm run build`, `node scripts/check-build.mjs`: clean.
- `python -m tests.browser_check` (the existing screens): first **failed**, and it was right to. The
  Protection line had been given the same list key as the Overview block, and the Overview was drawn
  twice. Fixed; passed after.
- Whole unit suite: first 1 error (a restore report without timings made the listing fail); fixed and covered; passed after.

Risks left open:
- The new screens have no automated browser test of their own; `tests/browser_check.py` was being
  changed by another session and was left alone. Follow-up.

## 1F Recovery rehearsal


Status: **passed, same host only.** Independent-host recovery is untested.

- [x] Dataset, versions, source counts and file digests recorded before the loss
- [x] A journal of timestamped rows, written before, during and after the backup, and through a quiet interval
- [x] Original made unavailable (its services stopped); its state folder not used again; timer started
- [x] Recovery on an empty second state folder with its own ports, from the repository and the kit only
- [x] Catalogue rebuilt, recovery mode, keys adopted, reconciled, project restored into a new project
- [x] Sign-in, denied access between people, a refused key of the original, API read and write, both poolers,
      private downloads, realtime, a function
- [x] Password recovery by link, without the mail leg
- [x] Rows, sequence, accounts, access rules, owners, triggers, grants and every file digest compared independently
- [x] Loss measured by component; database rebuilt to the newest stored moment for comparison
- [x] Other containers' identities compared before and after
- [x] Copy, second state folder and rebuild containers removed
- [ ] A separate computer. **Untested: none available.**
- [ ] A repository off this disk. **Untested: none authorised.**
- [ ] Password recovery mail in a local mail sink. **Untested: no mail service in a project's stack.**
- [ ] Shipment lookup and survey submission. **Untested: no such test clients here.**
- [ ] A second person following the runbook. **Untested.**

Files: `docs/backup-recovery/03-recovery-runbook.md`, `04-drill-report.md`, `05-operator-walkthrough.md`,
`screens/`; `velte/jobs.py` (a job typed at the computer is logged as an operator's, not the schedule's);
lab tools `exit_1f.py`, `exit_switch.py`, `rollback_check.py`, `shots_1e.py` (not part of the patch).

Tests run:
- `tools/exit_1f.py prepare`: 8 of 8 passed (third run; runs 1 and 2 passed 7 of 7 and 8 of 8 and were
  repeated to add writes during the backup, recorded digests, and a note and file unique to the run).
- `tools/exit_1f.py recover`: 27 of 27 passed. Hands-on 44 s; whole-project loss 184.5 s by the journal;
  database-only loss 11.6 s from the stored log.
- `tools/exit_switch.py`: 9 of 9 passed. A worker was killed during a backup, nothing ran for longer than
  a lease, and a worker started with `VELTE_BACKUPS=off` finished that job once; new work was refused;
  a due schedule did not fire; sets stayed listed and verifiable from the command line.
- `tools/rollback_check.py`: passed. The previous version's code opened a copy of the lab catalogue with
  the eight new tables, listed its project, and left the new tables untouched. The previous version's
  worker was not run against the lab (it has no port setting and would address the usual ports).
- Whole unit suite, browser check and interface build: see `02-test-evidence.md`.

Risks left open:
- Everything above is one computer and one disk. Losing this computer loses the project, the sets and the log.
- The recovery kit was a file on the same disk for the rehearsal. In use it must be kept somewhere else.
- A real replacement needs the pinned template and the container images fetched; that time is not measured.

Next action: the user decides whether to apply the patch to the installation; then an off-host repository
and a second machine for a real 1F.
