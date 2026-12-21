# Test evidence

All of it was run on 17 and 18 December 2026 (UTC) in the isolated copy
(`supabase-dr-lab`): its own state folder, catalogue, ports 34000 and up
(35000 and up for the second state folder), and made-up data. Raw outputs are
in the lab's `evidence/` folder, named below. They hold counts, names, times
and outcomes; no keys, passwords or row contents of anything real.

## Totals

| Kind | Passed | Failed | Skipped | Simulated |
|---|---|---|---|---|
| Unit tests, whole suite (final run, 18 December, after the restore and console-key changes) | 342 | 0 | 0 | — |
| Browser regression check (existing screens) | 1 run, 4 layouts | 0 | 0 | — |
| Interface: type-check, build, build check | 3 | 0 | 0 | — |
| Interface: lint | this work's 10 files clean | 1 error in a file this work did not touch, present before | 0 | — |
| Lab exit checks, scripted, 1A to 1F and the switch (final runs) | 118 | 0 | 0 | see below |
| 1E browser exit test, by hand | every item run | 0 | 1 item not done (screen reader) | 1 item |
| 1E keyboard-only walk-through (final run, on the job panel as it was before it was redone) | 41 | 0 | 0 | — |
| Restore of a project with pgmq, scheduled jobs, citext and GraphQL on (lab, real containers) | 8 | 0 | 0 | — |
| The same restore stopped with the earlier code, then retried as the same job with the fix | 4 | 0 | 0 | — |
| Kit and key from the console, in a browser, no terminal (lab) | 22 | 0 | 0 | — |

"Simulated" within the passed lab checks, so they are not read as more than
they are:

- **The replacement computer** in 1C and 1F is a second state folder on the
  same disk.
- **The S3 repository** is a stand-in process on this computer.
- **A failed upload** in 1E is that stand-in answering 500.
- **A due schedule, a missed run and retention over weeks** are unit tests
  with a moved clock, not days of waiting.
- **A full disk** is a unit test with the free-space answer replaced.

## Baseline, before any change

| Command | Result |
|---|---|
| `python -m unittest discover -s tests -p "test_*.py"` | 243 tests passed, as the task stated |
| `python -m tests.browser_check` | Passed |
| `npx tsc --noEmit`, `npm run build`, `node scripts/check-build.mjs` in `ui/` | Clean |

Run in the copy, never in the installation.

## Final run, 18 December 2026

| Command (from the copy's `src`, lab settings unset) | Result | Output |
|---|---|---|
| `python -B -m unittest discover -s tests -p "test_*.py"` | **327 passed** in 125 s | `final-unit.log` |
| `python -B -m tests.browser_check` | **Passed**: desktop and phone, light and dark | `final-browser-check.log` |
| `npx tsc --noEmit` | Clean | `final-ui.log` |
| `npm run build` | Clean | `final-ui.log` |
| `node scripts/check-build.mjs` | Clean | `final-ui.log` |
| `npm run lint` | **1 error, pre-existing**: `auth-extras.tsx:1088`, `react-hooks/set-state-in-effect` | `final-ui.log` |
| `npx eslint` on the 10 interface files of this work | Clean | — |
| After the keyboard fixes: `npx tsc --noEmit`, `npm run build`, `node scripts/check-build.mjs`, `npx eslint` on this work's files, `python -B -m tests.browser_check` | Clean; browser check **passed** | `keyboard-build.log`, `final-browser-check-2.log` |

Of the 327: 80 are new, in `tests/test_recovery.py`; 243 were there at the
baseline; 4 arrived with other sessions' changes taken into the copy on the
way. No test that existed before was changed or removed by this work.

### What the 80 new unit tests cover

Named for section 4 of the plan:

| Plan asks for | Covered by |
|---|---|
| Wrong organization | Nobody signed in, and nobody from another organization, reaches any recovery route |
| Expired session | A session that has ended is refused; a change without the page token is refused |
| Denied role | What each role may do: backup, restore, schedule, cancel |
| Key redaction | No answer carries a key, a password or a path; nothing that reads or signs is ever in the repository or the catalogue |
| Restore collision | There is no path that restores over a project. A restore needs a fresh preview from the same owner and the project's name; a preview runs out; a set changed since its preview is not restored. Asked twice is one restore (lab, 1B) |
| Duplicate job | One request key is one job; many hands at once start one job; a second backup of a project is refused while one runs; a due run starts once however many workers notice |
| Interrupted transfer | A transfer that breaks leaves nothing and the retry makes one set; a passing fault is retried after a wait and a lasting one is not; storage that stops answering is said and the job waits; a worker that died after publishing does not cause a second set |
| Full disk | Too little room to prepare; a full repository; enough room; a job that meets a full disk fails once with advice and publishes nothing |
| Corrupted manifest | A changed part is found by verification and the set marked; a part damaged on the way is noticed before anything is published; a tampered set cannot be previewed for restore. In the lab (1A, 11 cases): one byte changed in each of five sealed parts and in the manifest, a part removed, a tampered copy restored, the wrong key, signers that never signed it, and the untouched repository still verifying |
| Bad key | No keys, no backup; after rotation old sets still open with the old kit; a kit that is not this installation's finds nothing it can trust; wrong storage keys and a missing bucket are told apart |
| Missing file | A set gone from the repository is marked missing; a part removed is refused (lab); a missing log file is refused by name. A stored file missing from the project's own storage at backup time has **no test of its own** |
| Broken log chain | A missing log file, one nobody trusted signed, and a base backup without the log that completes it are all refused |
| Retention dependencies | Days and weeks kept; a set on hold, in use, or the latest good one is never removed; expiry removes only what the preview showed; an add-only repository keeps everything |

Also: leases and fencing, takeover of a dead worker's job, cancellation,
recovery mode, the feature switch, schedules across a clock change, catalogue
recovery, and the point-in-time window.

## Lab exit tests

Each ran against a real lab project (eleven services), with real workers and
a real console on its own port.

| Increment | Command | Final result | Output |
|---|---|---|---|
| 1A | backup of project A, restore into a new project, independent comparison, sign-in probe | Passed | `restore-1A-run4.log`, `A-before.json`, `C-after-1A.json` |
| 1A | tamper script, 11 cases | **11 of 11**: ten refused by name, and the untouched repository still verifies | `tamper-1A.json` |
| 1B | `tools/exit_1b.py backup`: six clicks at once, two workers, the one holding the job killed mid-export | **12 of 12** | `exit-1B-backup.json` |
| 1B | `tools/exit_1b.py restore`: through the console's API | **5 of 5**, 34 s, 9 of 9 application checks | `exit-1B-restore.json` |
| 1C | `tools/exit_1c.py protect`: schedule, folder and S3 repositories, catalogue copy | **13 of 13** | `exit-1C-protect.json` |
| 1C | `tools/exit_1c.py recover`: second state folder from repository and kit | **12 of 12** | `exit-1C-recover.json` |
| 1D | `tools/exit_1d.py`: log shipping, window, rebuild to a moment, refusals | **20 of 20** | `exit-1D.json` |
| 1E | by hand in the browser, lab console on 127.0.0.1:7440 | Passed, see below | `exit-1E.md` |
| 1E | `tools/keyboard_1e.py`: keyboard only | **41 of 41** (second run; first run 30 of 35) | `exit-1E-keyboard.json` |
| 1F | `tools/exit_1f.py prepare` | **8 of 8** (third run) | `exit-1F-prepare.json` |
| 1F | `tools/exit_1f.py recover` | **27 of 27** | `exit-1F-recover.json`, `restore-report-1F.json` |
| 1F | `tools/exit_1f.py tidy` | 1 of 1 | `exit-1F-tidy.json` |
| Switch and rollback | `tools/exit_switch.py` | **9 of 9** | `exit-switch-rollback.json` |
| Rollback, previous code | `tools/rollback_check.py` | Passed | `rollback-previous-code.json` |

### 1E in the browser

Passed: Back up now with eight steps and a pinned summary; a reload midway
through a backup and through a restore showed the same job; a failed upload
(simulated) went to Waiting with a countdown, then "Stopped here" after three
attempts with the reason, advice and Retry, and Retry finished the same job
once the fault was cleared; restore to a new project in 33 s; verification
report 9 of 9 at 1440 by 900 and at 375 by 812; Download report gave counts and
names only; Verify on a set whose parts were gone said "Failed verification";
Pause and Resume; a Reconnecting notice while the lab console was stopped; a
viewer's limited view; dark and light; the Protection line on Project
Overview; no content-security-policy or script errors.

Not done: a screen reader.

### 1E by keyboard only

`tools/keyboard_1e.py`, 18 December, against the lab console with a real lab
project. Nothing is clicked: every action is Tab, Shift+Tab, Enter, Space,
Escape, an arrow key or typing. At each focus stop it records the control's
name, whether its look changes when focused, and whether it is on screen.
Output: `exit-1E-keyboard.json` (final), `exit-1E-keyboard-run1.json` (first).

**Final run: 41 of 41.** Signed in; reached Backups & Recovery from the
sidebar and from the Protection line; used the console's skip link (2 presses
to the page, 28 without it); every focus stop on the overview named, visibly
focused and on screen, in page order; paused and resumed with Space; started
a backup with Enter and followed it to the end; opened and scrolled the job
log; searched, filtered and sorted the sets; opened a set, moved between its
panes with the arrow keys and Home, started a verification, closed the
details with Enter and with Escape; ticked and saved a schedule and saw it
after a reload; previewed a restore, typed the project's name, pressed Enter
and followed the restore into a new project to the end; opened a drill's
report and reached its download; and tabbed right round the page with no
trap. No script errors.

**First run: 30 of 35**, with two real faults in this work and three faults
in the test itself:

| Found | What it was | Outcome |
|---|---|---|
| After Enter on Back up now, focus fell back to the top of the page | The button is disabled while its job runs, and a disabled control cannot hold focus. The same happened after Verify and after starting a restore | Fixed: focus goes to the job's progress, which is now a named group |
| After closing a set's details, focus fell back to the top of the page | The Close button went away with the details | Fixed: focus returns to the set's row. Opening a set now takes focus to its details, and Escape closes them |
| Arrow keys did nothing on the set's pane tabs | They were announced as tabs but each was its own Tab stop | Fixed: left, right, Home and End move between them; the pane itself can be focused |
| Search, Verify, schedule Save reported as failing | The test's faults: it counted the "no match" line as a set, looked for Verify on the wrong pane, and its own probe kept sending a time field back to its first part | Test corrected; all three work by keyboard |

Not covered by this: a screen reader was not used. Names, roles and states
were read from the page, which is what a screen reader reads, but nobody
listened to one.

### Other projects

`tools/neighbours.sh` records the identity, start time and restart count of
every container on this computer that is not the lab's. Files
`neighbours-before-*.txt` and `neighbours-after-*.txt` for 1A, 1B, 1C and 1F
(and after the switch rehearsal): identical each time, 79 containers at the
end. A second lab project kept answering while another was backed up and
restored in 1A.

Not shown: the patched console starting against the installation's own
projects. That would have meant running against live state.

## What failed on the way, and what was done

Recorded because a clean table at the end hides how it got clean.

| When | What failed | Cause | Outcome |
|---|---|---|---|
| 1A, restore runs 1 and 2 | The database load stopped (`restore-1A-run1.log`, `run2.log`) | Foreign keys on the platform's own tables during load; then default API grants wider than the original's | Fixed in the restore; both are now caught by the comparison step. Runs 3 and 4 passed |
| 1B, first restore through the API | The job failed at its first step, `key_unavailable` (`exit-1B-restore-locked.json`, 2 of 3) | The reading key was, correctly, not on the computer; the API accepted the request anyway | The API now refuses before making a job and says how to unlock. Rerun passed 5 of 5 |
| 1E, whole unit suite | 1 error | A restore report without timings made the restores listing answer 500 | Listing made tolerant; test added; suite passed |
| 1E, browser regression check | Failed: two "Copy the project URL" buttons | A real fault of this work: two sibling views shared one React key, so Project Overview was drawn twice | Key made distinct; check passed |
| 1E, by hand | Two "connection lost" notices at once | The new page and the page above both announced it | The new page defers to the one above |
| 1F | A backup typed at the computer was logged as "Requested by the schedule" | Wording fell through to the default | Now "an operator at this computer"; test added |
| After applying, first use on the installation | `setup-keys` was given a kit path on a drive that does not exist. It made the keys, then failed to write the kit: keys whose reading key nobody holds | The command made keys before checking where the kit would go. The path was an example from the hand-over, on a computer with only drive C | Fixed: the destination is checked first and nothing is changed if it cannot be written; if writing still fails, the keys are put back. Test added (328 in the suite, `final-unit-2.log`). On the installation no set had been made with the lost key; `rotate-keys` replaces it |
| First restore of a real project on the installation | Stopped at Restore database: "The set needs database extensions this project cannot turn on: pgmq" | pgmq keeps itself in a schema of its own that exists only once it is turned on. The restore read "schema not there yet" as "cannot be turned on". No lab project had ever had pgmq on | Fixed: such an extension is turned on and makes its schema. The platform's own extensions the original had on (scheduled jobs, GraphQL) are now turned on in the copy too, so objects built on them restore. Reproduced in the lab with the earlier code, then the same job retried with the fix: 4 of 4 (`exit-pgmq-retry.json`); fresh restore 8 of 8 (`exit-pgmq-run.json`). Queues and their messages are not in a set: the manifest of every new set now says so |
| Using the installation | A restore needed `recovery unlock` typed in a terminal, and key setup needed a terminal too | The safe default (reading key off the computer) had no way round it in the console | Fixed: the Restore tab takes the kit as a file and lends its key to that one restore; the Overview sets up and replaces the key in two confirmed steps. 22 of 22 in a browser (`exit-keys-browser.json`), 9 new unit tests |
| 1F, first half, runs 1 and 2 | Passed, but did not prove enough | No rows written during the backup and no digests recorded (run 1); late note and file names reused (run 2) | Rehearsal script improved; run 3 reported |

## Pre-existing failures

- `npm run lint`: one error in `ui/src/components/project/auth-extras.tsx`
  line 1088, in the source as first copied. Not touched.
- None in the unit suite or the browser check.

## Untested

Listed in full in `06-release-recommendation.md`: a separate machine, an
off-host repository, a real S3 service, a PostgreSQL catalogue, a project of
real size, password-recovery mail, the business workflows, a second operator,
a screen reader on the new screens.

Added on 18 December and also untested: the kit and key screens by keyboard
alone and with a screen reader; two restores that each borrow a kit at the
same time; the redone job panel under the keyboard walk-through. A project's
message queues (pgmq) are not carried by a set at all: the extension is
turned on again in the copy with no queues, and every new set says so.
