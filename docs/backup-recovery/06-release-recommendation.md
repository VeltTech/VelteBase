# Release recommendation

18 December 2026. Phase 1 of the engineering plan, increments 1A to 1F.

## Highest proven milestone

**Local backup, verification and restore into a new project, with recovery of
the installation's catalogue, demonstrated end to end on one computer in an
isolated copy with made-up data.**

Nothing beyond that is proven. In particular, nothing here shows that Velte
survives the loss of this computer.

## Phase 1 release decision, result by result

| Question | Result |
|---|---|
| **Code completion** | 1A to 1E are built. 1D is built for the database only: it stores the log and rebuilds the database to a moment for checking, and does not yet put that database into a project. Point-in-time recovery has no console controls. |
| **Local demonstration** | **Passed**, in the lab copy: backup, tamper detection, restore, verification report, jobs surviving a killed worker, schedule and retention, catalogue recovery, the screens, the feature switch, a rollback with a job in flight. |
| **Off-host recovery** | **Untested.** No second computer and no outside storage were available or authorised. The S3 repository has only met a stand-in on this computer. The 1F rehearsal used a second state folder on the same disk. |
| **Point-in-time recovery** | **Passed same-host as a check of the database only.** Refuses a moment outside the stored window and a gap in the log. Stored files and settings are not covered. Not restorable into a project. |
| **Target: at most 15 minutes of work lost** | **Not met for a whole project.** Measured for the database log alone on this disk: 11.6 s in the rehearsal, about 69 s at worst seen. Files, functions and settings go back to the last recovery set, which with a daily schedule is up to a day. |
| **Target: working again within 4 hours** | **Measured same-host only**: 44 s hands-on for a project of 12 MB and 5 files. A replacement computer, fetching images, and a project of real size are unmeasured. |
| **Production authorization** | **Outside this assignment.** Needs a separate decision. |

## Recommendation

1. **Apply the patch to the installation behind its switch, as a local
   safety net, if the user wants it now.** It protects against a mistake, a
   bad migration or a damaged project. It is additions only: eight new
   catalogue tables, no gateway restart (`GATEWAY_REVISION` is unchanged),
   and `VELTE_BACKUPS=off` turns the console side off without removing
   anything. This is the user's decision and has not been done.
2. **Do not describe any project as protected against losing this computer**
   until a repository on another machine exists and a restore from it has
   been run on a different machine. The screens already say "on the same disk
   as the project" for exactly this reason.
3. **Do not rely on the 15-minute figure** for anything but the database's own
   contents, and not for an actual recovery until restoring a rebuilt
   database into a project is built and rehearsed.

## Open risks

| Risk | Why it matters |
|---|---|
| Every copy is on one disk | Disk loss, theft or ransomware takes the project, its sets and its log together |
| The recovery kit | Without it no set can be read, by design. In the lab it sat on the same disk. It must be kept off the computer, in two places, and a restore from the kept copy tried |
| S3 repository never met a real service | Request signing, listing at size, timeouts and what a provider does when removal is refused are unproven |
| PostgreSQL catalogue | New tables and added columns are verified on SQLite only |
| Size | The lab project is 12 MB. Export, sealing and load times, memory and free-space checks are unproven at gigabytes |
| Applying to the installation | The page token is now required on every request that changes something, not only `POST`. The interface already sends it; another client of the console's own API that uses `PUT`, `PATCH` or `DELETE` without it would be refused |
| Point-in-time storage growth | With the switch off and point-in-time left on, the database keeps handing over log that nobody ships; the spool grows. Switch point-in-time off first |
| New screens have no automated browser test | A later change could break them unnoticed |
| One recovery job at a time per worker | A long restore delays a scheduled backup of another project |

## Checks that were blocked, and by what

| Check | Blocked by |
|---|---|
| Recovery on an independent host | No second machine |
| Off-host or immutable repository | No outside storage authorised |
| Password-recovery mail in a mail sink | A project's services include no mail catcher |
| Shipment lookup, survey submission | No test clients for them here |
| A second operator following the runbook | One operator |
| The previous version's worker beside the new catalogue | It has no port setting and would have addressed the ports of running projects. Its code was shown to open the new catalogue instead |
| A screen reader on the new screens | Not done. The keyboard-only walk-through was: 41 of 41 after two focus faults it found were fixed |
| Startup of the patched console against the installation's own projects | Would mean running against live state. Shown in the lab instead: 79 other containers unchanged across every exit test |

## Next smallest action

Decide whether to apply the patch to the installation. If yes: install the
three packages, copy the files, build the interface, and the user restarts the
console; then `python manage.py recovery setup-keys`, move the kit off the
computer, and take one backup and one drill of a project that does not matter.

After that, in order: a repository folder on a different disk or machine;
1F again with a real second machine; restore of a point-in-time database into
a project.

## Was any live resource touched?

**No.** Nothing was written in the installation's folder or its state folder,
no live project or container was started, stopped, restarted, created or
removed, the console was not restarted, and `GATEWAY_REVISION` was not changed.
The installation's source was read to make the lab copy and to compare it
again when the patch was cut. No project's `.env` or key file was opened.
Container identities, start times and restart counts of every container that
is not the lab's were recorded before and after each exit test and were the
same each time.
