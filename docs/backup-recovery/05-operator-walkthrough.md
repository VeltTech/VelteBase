# Operator walkthrough

Where things are in the console, in the order you would use them. Every screen
here was driven in a browser against a lab project with made-up data.

## Before the first backup (once per installation)

In the console, as a workspace owner: **Backups & Recovery**, **Overview**,
**Recovery key**, **Set up recovery key**. No terminal is needed.

1. The browser saves the **recovery kit**, a small text file named
   `velte-recovery-kit-k-….txt`, usually into Downloads. Nothing on the Velte
   computer has changed yet.
2. Press **Choose the saved kit** and pick that file. Only now is the key in
   use. A kit that was never saved can therefore never be the key your sets
   are sealed for.

Then move the kit off this computer and keep more than one copy: it is the
only thing that opens a recovery set. The reading key is *not* kept on the
computer, so someone who takes the computer cannot read the sets.

**Replace key** on the same card makes a new key the same way. Sets already
made stay sealed for the earlier key: choose the earlier kit when asked and
the new kit opens those too; without it, keep the earlier kit.

Then say where sets are kept, in `repositories.json` in the state folder (see
the runbook). Until you do, sets go to a folder beside the projects, and the
console says plainly that this protects against a mistake, not against losing
the computer.

The same can be done at the Velte computer with `python manage.py recovery
setup-keys --kit-out <file>` (and `rotate-keys`). If the kit's folder does
not exist or cannot be written, the command says so and makes no keys.

## See whether a project is protected

Open the project. On **Project Overview**, under Services, the **Protection**
line gives the state in a few words (Protected, Needs attention, Not
protected) with the reason, and a link.

Open **Backups & Recovery** in the project's sidebar (the shield, above Import
data). The **Overview** tab shows:

- **Protection**, with every reason it needs attention, in order of weight;
- last good backup, next scheduled backup, where sets are kept and how far
  away that is (same disk, this computer, a network share, another site), and
  where the reading key is;
- **Recovery objectives**: the target beside what has actually been measured
  for this project, or the word *untested*. It never shows a target as met
  because a setting is on.

A viewer sees the protection summary only.

## Make a backup and follow it

Press **Back up now** (owners and developers). A panel pins to the top:

- the whole list of eight steps from the start: Check readiness, Establish
  consistent snapshot, Export database, Copy files, Capture configuration and
  functions, Encrypt and transfer, Verify stored set, Publish result;
- the step under way has a spinner and "In progress"; finished steps say how
  long they took; where a step can count (files, bytes) it shows the count,
  and where it cannot it says so and shows a moving bar rather than a
  made-up percentage;
- elapsed time, and **Cancel**, which stops at the next safe point.

You can leave the page or reload it: the job belongs to the worker, not to the
tab, and the page finds it again. Pressing the button twice makes one job.
**Pause updates** freezes the page while you read; the pill changes from Live
to Paused.

When it finishes: "Backup complete" and **Open the recovery set**.

## When a backup does not finish

The step it stopped at turns amber (*Waiting*) while Velte tries again by
itself, with the reason and a countdown, for up to three attempts. If it still
fails the step turns red (*Stopped here*) with:

- **Why it stopped**, in a sentence, for example `The repository "bucket"
  could not take a file`;
- what to do about it;
- **Retry**, which runs the same job again and keeps what was already
  verifiably done.

**Job log** under the steps has the dated lines. They hold step names, counts
and reasons, never data, passwords, keys or signed links.

The project's Protection then reads "The last backup did not finish" until a
backup succeeds, and the bell in the top bar carries the same alert.

If the page says **Reconnecting** and "Showing saved activity", Velte itself
is not answering: what you see is the last confirmed state, and it updates
again by itself.

## Look at the sets

The **Backups** tab lists every recovery set, newest first, with what it holds
and its state: *Verified*, *Restore tested*, *Failed verification*, *On hold*.
Search by date or name, filter, sort.

Select one. The panel at the bottom has four tabs:

- **Overview**: when the project was as this set has it, size, counts,
  functions, where it is kept, which key seals it;
- **Steps**: how it was made;
- **Verification**: every check run against it, and against the copy if it
  has been restored;
- **Log**.

**Verify** reads every stored part back and compares it with the signed list.
**Keep until released** stops retention from removing it.

## Restore a copy

The **Restore** tab (owners only). A restore never writes over a project.

1. Choose the set and press **Preview restore**. Source and destination are
   shown side by side: what the set holds; the new project it will make, with
   new keys; space needed against space free; anything that would stop it; and
   the list of what a restore does not bring back.
2. If the reading key is kept off the computer, the preview shows **Recovery
   kit needed**. Press **Choose recovery kit file** and pick the kit. The page
   says at once whether that kit opens this set; a kit made for another key is
   refused by name ("sealed for key k-…"). The key is put on the Velte
   computer for this one restore and taken off again when the restore ends
   (after two hours at the latest if it stopped and was not retried).
3. Type the project's name to confirm which project this is, then **Restore
   to a new project**. The preview is good for ten minutes and for one
   restore.
4. Eight steps again: Validate set and keys, Reserve isolated destination,
   Restore database, Restore files, Configure services, Run application
   checks, Reconcile, Publish report.

The copy appears in the Projects list as "*name* (restored *date*)". Nothing
is routed to it.

## Read the result

The **Recovery drills** tab lists every restore with its outcome. **Verification
report** opens it in the page:

- the result in one line (*The copy matches the set*, or what differs);
- what was brought back, how long it took, and from where;
- each check run against the copy, passed or failed;
- the comparison with what the set says the project held;
- what no restore brings back.

**Download report** gives the same as a file with counts, names and outcomes
only: safe to attach to a ticket.

When you are done with a copy, delete it from the Projects page.

## Schedules

The **Schedules** tab (owners change it): back up every day at a time in a
named time zone, how many daily and weekly sets to keep, and which repository.
Below it, **What retention keeps** shows, set by set, what would be kept and
why, and what would expire. The latest good set, sets on hold, sets being
restored and anything from the last 24 hours are never removed.

A run missed while the computer was off is made up when it is next on, once.
If no worker is running, the page says that no scheduler is running rather
than showing a next run that will not happen.

## Point-in-time recovery (database only)

Not in the console yet. At the Velte computer:

```powershell
python manage.py recovery pitr-enable <project ref> --restart-database
python manage.py recovery pitr-status <project ref>
```

It restarts that project's database once (about a second and a half in the
lab). From then on the worker stores the database's log about once a minute,
and the Overview tab's objectives say "on, database only". Stored files and
settings still come from recovery sets.

## Without a mouse

Everything on these screens works from the keyboard.

- **Tab** and **Shift+Tab** move between controls; the first Tab on any page
  offers **Skip to content**.
- **Enter** follows a link or presses a button; **Space** presses a button or
  ticks a box.
- Starting a backup, a verification or a restore moves focus to the job's
  progress, so the next Tab is the job log, Cancel or Retry.
- In the list of sets, **Enter** on a set opens its details and moves focus
  there. **Left** and **Right** move between Overview, Steps, Verification
  and Log. **Escape**, or Close details, closes them and puts focus back on
  the set's row.
