# Branches

A branch is a copy of a project to try changes on before production gets
them: a migration, a new policy, a function. It is a Velte project of its own,
with its own services, ports, keys and address, linked to the project it was
made from. Production is only read while the copy is made and keeps running.

## Where it is

In the top bar, after the project's name: the branch chooser. It shows
**main** with a **Production** tag on the project itself, and the branch's
name with a **Branch** tag on a branch. Choosing another branch opens that
project, so Connect, API Keys and every tool then point at the branch.

**Create branch** and **Manage branches** are at the foot of the chooser. Both
open the **Branches** page (also found by searching for "Branches").

## Making one

1. **Branch name**: 1 to 40 letters, digits, dots, dashes, underscores or
   slashes, such as `staging` or `feat/login`. `main`, `production`, `prod`
   and `master` are production's own, and a name is used once, whatever its
   case. The project is called `<production> (<name>)`.
2. **What the branch gets**:
   - **Structure only** (the default, and what a developer may choose):
     schemas, tables, views, functions, triggers, policies, grants,
     extensions and the storage buckets' settings. Every table starts empty;
     there are no accounts and no stored files. Nothing a person put into
     production reaches the branch.
   - **Structure and data** (workspace owners only): all of that, and every
     row, account and stored file production has at that moment. Real
     people's data then sits in the branch, so keep such a branch on this
     computer and delete it when done.
3. **Create branch**. The page follows it step by step, as a backup or a
   restore is followed: production's snapshot, the export, the new project,
   the load, the checks and the comparison with what was copied. One branch
   is made at a time for a production project.

The copy never leaves this computer and is never stored: it is read into a
working folder, loaded into the branch and removed. No recovery key is needed.

Never copied: signed-in sessions; secrets in the database vault, scheduled
database jobs, message queues and queued outbound requests; email, outside
sign-in provider and address settings (the branch keeps its own, so it cannot
send mail to production's users).

## Afterwards

A branch is a copy made once. It does not follow production, and nothing is
merged back: when a change works on the branch, make the same change on
production (for example by running the same migration there).

Pause or delete a branch from its own **Settings** page. Production cannot be
deleted while it has branches; delete them first. Members given access to
production are given each branch made from it.

## Who may do what

| | Viewer | Developer | Owner |
|---|---|---|---|
| See branches and open them | yes | yes | yes |
| Create a structure-only branch | no | yes | yes |
| Create a branch with data | no | no | yes |
| Cancel or retry a branch being made | no | structure-only | yes |
| Delete a branch | no | no | yes |
