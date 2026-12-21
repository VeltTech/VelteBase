# Backup and Disaster Recovery Centre: handoff

Phase 1 of the engineering plan (`Velte-Claude-Execution-Plan.md`), increments
1A to 1F. 18 December 2026.

Everything was built and run in an isolated copy of the source with its own
state folder, catalogue, ports and made-up data. **Nothing has been applied to
the installation, and no live resource was touched.**

## Status

| | Result | What that rests on |
|---|---|---|
| **Local backup and restore** | **Passed**, same host | A sealed, signed recovery set of a lab project; a changed byte is refused; restored into a new project in every increment and compared with the original each time |
| **Independent host and catalogue recovery** | **Simulated** on the same host. **Untested** on a separate machine | A second, empty state folder on the same disk, rebuilt from the repository folder and the recovery kit alone: 27 of 27 checks |
| **Point-in-time database recovery** | **Passed** same host, as a check of the database only | Rebuilt to a chosen moment in a container with no network and read; moments outside the window and a gap in the log are refused. It cannot yet be put into a project. Files and settings are not covered |
| **Database loss within 15 minutes** | **Measured** for the database's log only, same disk: 11.6 s, about 69 s at worst. **Not met** for a whole project | Files, functions and settings return to the last recovery set. In the rehearsal that was 184.5 s earlier because the set was three minutes old; on a daily schedule it is up to a day |
| **Application available within 4 hours** | **Measured** same host only: 44 s hands-on | A 12 MB project with 5 files. Preparing a replacement computer and a project of real size are **untested** |
| **Storage and configuration reconciled** | **Passed**, same host | Rows, sequence, accounts, access rules, owners, triggers, grants, and the digest of every file as served by the copy; settings that must not be carried over are listed in each report |
| **Other projects unaffected** | **Passed** in the lab. Not exercised on the installation | Identity, start time and restart count of 79 other containers identical before and after each exit test; `GATEWAY_REVISION` unchanged |
| **Production change** | **Outside this assignment** | Requires a separate decision |

Words used: **passed** means run for real against the lab's own project;
**simulated** means a condition was stood in for; **measured** means a number
was taken, with its scope stated; **untested** means not run.

## Documents

| | |
|---|---|
| [01 Implementation summary](01-implementation-summary.md) | Files, reused parts, dependencies, catalogue changes, switches, decisions |
| [02 Test evidence](02-test-evidence.md) | Commands, dates, totals, what failed on the way |
| [03 Recovery runbook](03-recovery-runbook.md) | Rebuilding on a clean computer from the repository and the kit |
| [04 Drill report](04-drill-report.md) | The rehearsal of 18 December: times, loss, reconciliation, access checks |
| [05 Operator walkthrough](05-operator-walkthrough.md) | Using the screens and the command |
| [06 Release recommendation](06-release-recommendation.md) | Highest proven milestone, open risks, blocked checks, next action |
| [Working checklist](CHECKLIST.md) | What was done in each increment, files, tests, risks |
| `screens/` | Eleven screenshots of the new screens, made-up data |

## The patch

`velte-backup-recovery.patch`, in the root of the lab folder
(`Desktop\Velte\supabase-dr-lab`), is the whole change against the
installation's source as it stood when the patch was cut: 9 files changed,
37 added (26 of source, tests and documents, 11 screenshots). It holds no
state, no keys, no recovery sets and no data, and was scanned for the lab's
own passwords and keys before it was written out.

It was cut by comparing the installation's files, read only, with the lab's,
after checking that no file it changes had been altered in the installation
since the lab took its copy. Applied to a copy of the installation's files it
gives the lab's files byte for byte.

**Applying it is the user's decision and has not been done.** It would mean,
from the installation's folder:

1. `git -c core.autocrlf=false apply --check <path to the patch>`, then the
   same without `--check`. The setting keeps line endings as they are.
2. `pip install -r requirements.txt` in the Python environment the console
   runs from (three new packages).
3. `npm run build` in `ui/`. The console serves that folder directly, so
   this changes what it shows at once.
4. The user restarts the console and the worker. The new tables are made at
   that start. No project's gateway is restarted: `GATEWAY_REVISION` is
   unchanged.
5. `python manage.py recovery setup-keys`, and the recovery kit moved off
   the computer.

If the installation's files have moved on by then, step 1 says so and changes
nothing; the patch is then cut again from the lab.

To go back: `VELTE_BACKUPS=off` first if a quick stop is wanted, then
`git -c core.autocrlf=false apply -R` with the same patch, rebuild the
interface, restart. The new tables stay and are ignored by the previous code
(shown on a copy of the lab catalogue).

## Follow-ups noticed, not acted on

- `ui/src/components/project/auth-extras.tsx:1088` fails `npm run lint`
  (`react-hooks/set-state-in-effect`). It is in the source as first copied and
  is not part of this work.
- No automated browser test covers the new screens; `tests/browser_check.py`
  was another session's file while this was built.
- Point-in-time recovery: console controls, and restoring the rebuilt
  database into a project.
- With `VELTE_BACKUPS=off` and point-in-time left on, the log spool grows.
- A screen reader on the new screens (the keyboard-only walk-through is done:
  41 of 41).
- The console's page is 28 Tab presses from the top without the skip link
  (2 with it). That is the shell's, on every page, not this work's.
- A stored file missing from a project's own storage at backup time has no
  test of its own.
- The S3 repository against a real service, and the new tables on a
  PostgreSQL catalogue.
