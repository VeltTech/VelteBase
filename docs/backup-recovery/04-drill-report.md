# Drill report: recovery rehearsal of 18 December 2026

**What this was.** A rehearsal on **one computer**. The "replacement computer"
was a second, empty state folder with its own catalogue and its own port range
(35000 and up) on the same Windows machine, and the repository was a folder on
the same disk. No computer was replaced, nothing crossed a network, and no
copy of anything left this machine. It shows that the procedure works and
measures it at lab size. It does **not** show that Velte survives the loss of
this computer.

Script: `tools/exit_1f.py` (`prepare`, `recover`, `tidy`). Evidence:
`evidence/exit-1F-prepare.json`, `exit-1F-recover.json`, `restore-report-1F.json`,
`neighbours-before-1F.txt`, `neighbours-after-1F.txt`. Result: **27 of 27 checks
passed** in the recovery half, 9 of 9 in the first half.

## The project and its data (all made up)

| | |
|---|---|
| Project | "Lab A", made for this work, eleven services |
| Versions | PostgreSQL 17.6 (database image `supabase/postgres:17.6.1.136`), Docker 28.5.1, Python 3.12.10 |
| Database | 11.9 MB on disk; 4 application tables; 2 sign-in accounts; 10 notes under row-level rules; 5 access rules; one sequence; triggers; a role with a grant |
| Stored files | 5 private files, 612 KB, each with a recorded SHA-256 digest |
| Functions | `hello`, `pilot-status` |
| Journal | A table the rehearsal writes a timestamped row to, kept as its own list of what was written and when: 149 rows by the moment of loss |

This is a very small project. The times below would not hold for a large one:
the database load and the file copy grow with size, and here they are a
fraction of the total.

## What happened, in order (UTC)

| Time | Event |
|---|---|
| 07:46:24 | Start. The same sign-in, access, file, function and realtime checks later run on the copy were first run on the original, and passed, so a failure on the copy would mean something |
| 07:46:58 | Point-in-time recovery on; base backup of the database stored (5.2 MB sealed) |
| 07:47:02 to 07:47:06 | **Recovery set** `20261218T074702Z-3e1bda` made while 14 journal rows were being written, one every 0.3 s. Its consistent moment: **07:47:04** |
| 07:47:06 to 07:50:07 | Work went on: a journal row every 5 s, one note by a signed-in person, one new private file. The worker, left alone, stored the database's log about once a minute |
| **07:50:08.5** | **Loss.** The original project's services were stopped and its state folder was not used again |
| 07:52:36 | Recovery began on the empty state folder, with only the repository folder and the recovery kit |
| 07:53:19 | Project restored into a new project, checked and reconciled |
| **07:53:25** | Application checks finished |

The two-and-a-half minutes between the loss and the start of recovery are the
pause between the two halves of the script, not work.

## Recovery times

| Step | Seconds |
|---|---|
| List what the repository holds, trusting only the kit's signers | 1.3 |
| Rebuild the catalogue (recovery mode on) | 0.9 |
| Adopt the keys | 1.2 |
| Reconcile the catalogue with what is here | 1.8 |
| Restore the project into a new one (34.4 s by its own report: 31.6 s to have the new project's services up and the database loaded, 2.1 s for files, the rest settings, checks and comparison) | 35.7 |
| Leave recovery mode | 1.6 |
| Application checks | 1.9 |
| **Hands-on total** | **44.4** |
| Wall clock from loss to verified, pause included | 196.7 |

Target: working again within 4 hours. **Measured same-host: under four
minutes including the pause.** Not measured: preparing a real replacement
computer (installing Docker, fetching the pinned template and the container
images), bringing the repository to it, and a project of real size. Those are
likely to be most of a real recovery's time.

## What was lost

| Component | Recovered up to | Lost before 07:50:08.5 | How it was established |
|---|---|---|---|
| **Whole project** (database, accounts, files, functions, settings), from the recovery set | 07:47:04 | **184.5 s** | The copy holds 107 of the 149 journal rows. Every row written before the set's moment is there, including the 10 written while the backup was running; every row from that moment on is absent, including 4 written during the backup after its moment. The note and the file made after the set are absent |
| **Database only**, from the stored log | 07:49:59.4 | **11.6 s** (2 journal rows) | The database was rebuilt to the newest stored moment in a container with no network, read, and removed. It held 147 of 149 journal rows and the note made after the set. It held the *record* of the late file but the log does not carry file contents |

Read these with care:

- 184.5 s is small only because the rehearsal chose to lose the project three
  minutes after a backup. **With a daily schedule the same loss is up to a
  day.** The 15-minute target is not met by recovery sets, and this rehearsal
  does not show otherwise.
- 11.6 s is for the database alone, on this disk. Across 1D and 1F the worst
  measured was about 69 s. The rebuilt database was read in a check container;
  **putting it into the restored project is not built**, and stored files have
  no point-in-time recovery at all.
- Nothing was lost silently. The restore report states the set's moment, and
  the journal comparison accounts for every row.

## Reconciliation

Independent of the restore's own comparison, the copy was asked what it holds
and that was compared with what the original reported just before the set:

| Compared | Result |
|---|---|
| Notes (every row, with owner and trigger-written column) | Same |
| Profiles made by a trigger on sign-up | Same |
| Sequence position | Same |
| Accounts (IDs and addresses) | Same |
| Access rules on `public`, `lab` and `storage` (text of each) | Same |
| Table and sequence owners | Same |
| Triggers | Same |
| A grant to a custom role | Same |
| Stored objects (bucket, path, owner, size) | Same |
| **Digest of each of the 5 files as the copy serves it** | **Same, 5 of 5** |

The restore's own report: 56 database entries, 4 tables, 119 rows, 2 accounts,
5 files, 2 functions; reconciled; no version difference; 17 default grants
wider than the original's removed.

Settings kept apart on purpose (`SITE_URL`, `API_EXTERNAL_URL`,
`SUPABASE_PUBLIC_URL`): the copy keeps its own local addresses.

## Access checks on the copy

| Check | Result |
|---|---|
| Two people sign in with their own passwords | Passed |
| Each reads only their own rows | Passed |
| Each is refused the other's private file; each downloads their own | Passed |
| A guest reads no rows and is refused the database function | Passed |
| **A key of the original project is refused by the copy** (401) | Passed |
| Data API reads; a write by a signed-in person | Passed |
| Session pooler and transaction pooler | Passed |
| Realtime: a signed-in person subscribed and received their own insert | Passed |
| Edge function `pilot-status` for a signed-in person | Passed |
| Password recovery: recovery link, new password set, new one signs in, old one refused | Passed, **without the mail leg** |
| Password recovery mail arriving in a local mail sink | **Untested**: the project's services include no mail catcher, and mail settings are deliberately not carried into a copy |
| Synthetic shipment lookup, synthetic survey submission | **Untested**: no such test clients exist here |

## Isolation

- The copy got a new reference (`08980eba9766dcd6aaac`), its own ports
  (35003 to 35005), and newly made keys.
- Not carried over, as listed in the report: sessions and refresh tokens;
  vault secrets, scheduled database jobs and queued outbound requests; single
  sign-on providers and OAuth clients; mail, outside sign-in provider and
  address settings; passwords of database login roles; additions inside the
  platform's own schemas.
- **Promotion and public routing: not done.** The copy was reachable on this
  computer's loopback ports only.
- **Other projects:** the identity, start time and restart count of all 79
  other containers on this computer were recorded before and after. Identical.
  None was restarted, recreated or removed. `GATEWAY_REVISION` was not
  changed, so starting this version restarts no gateway.

## Exceptions and manual steps

- The pinned project template was copied from the lab's first state folder
  instead of being fetched with `manage.py prepare`. A real replacement
  computer needs internet access once for that, or a carried copy.
- The first half was run three times. Run 1 passed but lacked two things the
  plan asks for (rows written during the backup, and file digests recorded
  before the loss). Run 2 added them but reused run 1's late note and file
  names, which would have made the "written after the set is absent" check
  meaningless. Run 3 is the one reported. No product fault was found in any
  run; the changes were to the rehearsal.
- One product wording fault was found and fixed on the way: a backup typed at
  the computer was logged as "Requested by the schedule". It now says "an
  operator at this computer".

## Cleanup

The recovered copy, its containers, volumes and network were removed and
confirmed gone; the second state folder was deleted; no point-in-time rebuild
container or volume was left. The original lab project was started again for
the switch-off rehearsal and removed with the rest of the lab at the end.

## Screens (made-up data)

In `screens/`: `01-project-overview-protection`, `02-backups-overview`,
`03-backup-started`, `04-backup-complete`, `05-recovery-sets`,
`06-set-verification`, `07-restore`, `08-schedule-and-retention`,
`09-drill-report`, `10-drill-report-phone-dark`, `11-overview-phone-dark`.
They are from the lab console after the 1E browser test; the restore they show
is that test's (33 s), not this rehearsal's, which ran from the command line
on the second state folder.
