# Recovery runbook

For the person who has to bring a Velte project back. It assumes the computer
that ran Velte may be gone, and that you have two things from before the loss:

- **the repository**: the folder or bucket the recovery sets were written to;
- **the recovery kit**: the text file made by `recovery setup-keys`. It names
  who signs recovery sets and holds the key that opens them.

Without the kit nothing in the repository can be read or trusted. Without the
repository there is nothing to read. Everything else can be rebuilt.

Every command below is run from the Velte source folder. `python manage.py
recovery status` at any point says where things stand.

> What has been rehearsed: this whole procedure, on one computer, with a second
> empty state folder standing in for the replacement computer and the
> repository on the same disk (see `04-drill-report.md`). What has not: a
> separate machine, and a repository reached over a network.

## 1. What the replacement computer needs

1. Docker Desktop with the Linux engine, running. `docker info` must answer.
2. Python 3.12 or newer, and the Velte source at the same version that made
   the sets (or newer). `pip install -r requirements.txt`. The three packages
   recovery adds are `pyrage`, `cryptography` and `tzdata`.
3. The pinned project template: `python manage.py prepare`. This needs
   internet access once (GitHub and the container registries), or
   `python manage.py prepare --checkout PATH` from a copy you already have.
4. Room: free disk of about twice the largest project, and about 1.4 GB of
   Docker memory per project you will run.
5. If another Velte already runs on this computer, give this one its own state
   folder and port range before anything else, so the two cannot meet:

   ```powershell
   $env:VELTE_STATE = "D:\velte-recovery\state"; $env:VELTE_PORT_BASE = "35000"
   ```

Do not start the console yet.

## 2. Point Velte at the repository

Write `repositories.json` in the state folder. For a folder:

```json
{ "repositories": { "vault": { "kind": "folder", "path": "E:\\velte-vault" } } }
```

For a bucket: `"kind": "s3"` with `endpoint`, `region`, `bucket`, `keyId` and
`secret`. Use keys that can read; recovery does not need to remove anything.

```powershell
python manage.py recovery repositories
```

It must say the repository can be reached. An empty place, or a different
repository at the same address, is refused rather than started afresh.

## 3. See what can be recovered

```powershell
python manage.py recovery sets --kit E:\keys\recovery-kit.txt
```

Each project is listed with its recovery sets, newest first. Only sets signed
by a signer the kit names are shown as trusted. Without `--kit` a clean
computer trusts no signer and lists nothing: that is intended.

## 4. Rebuild the catalogue

```powershell
python manage.py recovery catalogue-restore --kit E:\keys\recovery-kit.txt
python manage.py recovery adopt-keys --kit E:\keys\recovery-kit.txt
```

The first brings back the list of organizations, members, projects, schedules
and recovery sets from the newest catalogue copy in the repository, and puts
the installation in **recovery mode**: no backup runs, no schedule fires, and
every console page says so. The second makes this computer a signer and sealer
again, using the same keys.

Members sign in with the passwords they had. Nothing here sends mail.

## 5. Compare the catalogue with what is really here

```powershell
python manage.py recovery reconcile
python manage.py recovery reconcile --apply
```

The first only reports: each project as *running here* or *lost*, sets that
are in the repository but not the catalogue and the other way round, and jobs
that were under way. Read it. The second records it: lost projects are marked
failed and are **not** started; nothing is created or removed.

## 6. Restore a project

```powershell
python manage.py recovery restore <project ref> <set id> --owner owner@example.com --kit E:\keys\recovery-kit.txt --repository vault
```

A restore never writes over anything. It makes a **new project** with a new
reference, its own ports and newly made keys, loads the database and files
into it, applies the settings that are safe to carry over, runs its checks and
compares the result with what the set says the project held. The report is
written to `reports\` in the state folder and shown under **Backups &
Recovery → Recovery drills**.

Not carried over, on purpose, so a recovered copy cannot reach real people:
outgoing mail settings, outside sign-in providers, public addresses, secrets
in the database vault, scheduled database tasks, and passwords of database
login roles. The report lists them. Set them again only when the copy is to
take over.

Repeat for each project that is needed. Restore the most important first:
each takes memory.

## 7. Check before anyone relies on it

The restore's own checks cover: every service running; sign-in answering; the
data API answering with the project's key and refusing without one; accounts
listed; a sample of stored files downloading the same; a private file refused
to a guest; the database answering through the session pooler and the
transaction pooler.

Then check as the application does:

- one person signs in with their own password and sees only their own rows;
- a second person is refused the first person's private file;
- a realtime subscription receives a change;
- a function answers;
- the application's own records (orders, messages, whatever it keeps) end
  where you expect. **Anything written after the set's time is not there.**
  The report states the set's time; the difference from the moment of loss is
  what was lost.

If point-in-time recovery was on, `python manage.py recovery pitr-window <ref>
--kit ...` says up to which moment the database's log was stored, and
`pitr-rebuild <ref> --time <moment> --kit ...` rebuilds the database as it was
then in a container of its own and reports what it holds. That proves what the
log can give and lets you read rows out by hand. It does not yet put that
database into the restored project, and it does not cover files.

## 8. Leave recovery mode

```powershell
python manage.py recovery reconcile --apply
python manage.py recovery finish
```

`finish` is refused until the catalogue has been reconciled. After it,
schedules and backups run again. Check each project's **Protection** line:
the restored copy has no schedule of its own until you give it one.

Applications still point at the old addresses and hold the old keys. Changing
them, and any public routing, is a separate, deliberate step that this runbook
leaves undone.

## 9. If it goes wrong

| What you see | What to do |
|---|---|
| "trusts no signer" | Pass `--kit`. On a recovered installation, run `adopt-keys`. |
| "The set needs database extensions this project cannot turn on" | Fixed on 18 December 2026 for extensions that keep their own schema (pgmq). If it names another extension, the destination's database image does not have it: restore on a computer with the same Velte version as the original |
| "The reading key is not on this computer" | In the console, choose the recovery kit file on the Restore tab. At the command line: pass `--kit` to the restore, or `recovery unlock --kit ...` and `recovery lock` afterwards. |
| A set "failed verification" or "is not in the repository" | Do not use it. Take the next older set. |
| The restore job failed | Its last line says why and what to do. Nothing existing was touched. If it had begun a destination, that half-made project stays in the Projects list: delete it there. Run the restore again; it makes a fresh destination. |
| "too little free space" | Free disk, then run it again. |
| A project "did not become ready" | Docker is short of memory. Stop a project you do not need yet. |

## 10. Rolling back

- **A restore**: delete the restored project from the Projects page. The
  original and every recovery set are untouched by a restore.
- **The catalogue recovery**: it only ever wrote to the new state folder.
  Stop, delete that folder, start again from step 2.
- **The feature itself**: set `VELTE_BACKUPS=off` and restart the console and
  worker. The console starts no new backup, verification or restore and no
  schedule fires; a job already queued or running is still finished by the
  worker; existing sets stay listed, reports stay readable, and the `recovery`
  command at this computer still backs up, verifies and restores. Log
  shipping for point-in-time recovery stops too, so switch that off per
  project first (`recovery pitr-disable <ref> --restart-database`) or its
  waiting log grows inside the project.
- **The code**: the catalogue changes are additions only (eight new tables,
  five new columns on one of them), so the previous console and worker run
  against the same catalogue and ignore them. Put the previous `velte/`,
  `manage.py` and `ui/out` back and restart. Recovery sets already written
  stay in the repository and can be read again by this version later.

## 11. Cleaning up after a rehearsal

1. Delete each restored copy from the Projects page (or `python -m
   tests.recovery_lab destroy` in a lab).
2. `docker ps -a --filter label=velte.pitr=1` and `docker volume ls --filter
   label=velte.pitr=1` must both be empty.
3. `python manage.py recovery lock` if the reading key was unlocked.
4. Remove the rehearsal's state folder.
5. Put the recovery kit back where it is kept, off the computer.
