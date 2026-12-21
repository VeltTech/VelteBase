# Copy a hosted Supabase project into Velte

The same guide is in the console, under **Guide → Importing from a cloud project**, and the **Import data** page links to it. Change the two together.

This is a one-time transfer into a fresh project. The source stays online. Changes made after the database snapshot are not synchronized. A successful transfer does not change any application's connection settings.

## Before the first trial

Use a source you control and trust. Its functions, triggers and other SQL definitions can run in the destination. Rehearse with a private test database and synthetic records. Keep a separate, restorable backup of the database, files and application configuration.

- Run Docker Desktop and Velte on the same computer as the import. Use the same Windows account, Velte folder and catalog settings as the running console.
- Install PostgreSQL command-line tools 16 or later, at least as new as your source server. The importer checks the Windows installation folders and PATH. Set `PG_BIN` to the tools' bin folder for a custom installation.
- The destination PostgreSQL major version must be at least the source version. Velte turns on the extensions your source uses, such as `citext` or `pg_trgm`, as part of the copy, and the check lists them first. It stops only for one this Postgres does not have. Review custom roles, grants and any dependencies on managed services.
- Leave the new destination unused. Velte allows its empty `pilot_jobs` table and `pilot-files` bucket. It refuses occupied projects and source conflicts with these sample names.

## Check, then copy

1. Open the [local console](http://127.0.0.1:7340) as a workspace owner. Open a project and choose **Import data → New project**. Follow the six setup steps. Only the active step spins. The progress summary stays pinned as you scroll unless you turn off the pin. When the final check passes, Velte opens the import form automatically.
2. In the [cloud dashboard](https://supabase.com/dashboard/projects), open the source project and choose **Connect → Session pooler → URI**. You can leave the password placeholder in place. You can also use your app's standard project URL (`https://<project-ref>.supabase.co`). Velte uses the direct database host for a project URL. If that host is unreachable, choose **Change source** and use the shared session pooler URI instead.
3. Paste one address into **Connection string** and select **Use this address**. Velte strips an embedded password and driver options locally and shows the host it will use. A supported transaction-pooler address on 6543 is converted to port 5432 for the import. Check the source project reference and destination name. Nothing is contacted or moved at this point.
4. Download the database certificate from the source project's Database Settings, under SSL Configuration, and choose it under **Database certificate**. Velte needs it to prove it is talking to your database, and keeps it once it has worked, so later imports do not ask again.
5. Type the source database password under **Cloud database password** and select **Check the source**. The password goes to Velte on this computer, is used for this one import and is kept nowhere.
6. Read what the check found: the source reference, destination name, database version, schemas and counts. **Supabase Auth accounts** counts only the accounts in Supabase's own sign-in service, and **Supabase Storage** only its own buckets. An application that keeps its users in its own tables, or its files in another service, shows none there: its tables are copied like any other, and its outside files stay where they are. Nothing has been written yet. The check tests connectivity and basic compatibility. Supabase's cloud services are often newer than the ones a Velte project runs. Where a bucket uses a setting Velte's Storage does not offer yet, such as file versioning or lifecycle rules, the check says so and the bucket is copied without it. Sign-in data Velte has no place for stops the check by name. The actual copy can still uncover incompatible columns, unsupported dependencies or permission problems. A check left unanswered for 10 minutes closes itself.
7. Select **Copy the database**, or **Cancel** to write nothing. Keep Velte running until the page says **Database imported**.

The eight database steps cover connection, inspection, approval, database structure, data, access rules, verification and commit. The summary stays pinned while you scroll. Only the active step spins. The approval step waits for your decision. Table counters advance as each table finishes. Open **Transfer log** to see recent details, newest first.

You can refresh **Import data** or return to the same project to follow an active import. A temporary connection loss pauses the indicator until Velte responds. If a step fails, review the message beside it before retrying. A running console from before this update groups some steps together. Let any active transfer finish before restarting Velte to enable all eight steps.

The same steps can be run from Windows PowerShell on the Velte host instead, for anyone who would rather not type the password into a browser: open **Run it from PowerShell instead**, run the **Preview only** command, then the **Copy database** command, and select **Check import status**. That command takes the password at a hidden prompt and accepts `--ca` followed by the certificate's local path.

The database transfer uses a read-only source snapshot for application definitions and rows. It streams data into one destination transaction and checks row counts before committing. It copies application tables, sequences, views, functions, constraints, triggers, row security policies, user accounts, identities, compatible MFA factors and bucket definitions. It includes supported Storage policies and unfiltered application memberships in the Realtime publication. The original service schemas stay in place.

The importer omits active sessions, other managed service history, custom database role definitions and passwords, migration history, Vault secrets, scheduled jobs, OAuth and email configuration, Edge Functions and physical file contents. Foreign tables, PostgreSQL large objects, filtered Realtime publications and incompatible types need separate planning. Review materialized views and refresh their contents.

## Copy and verify files

This step copies files kept in Supabase Storage. When the source has no Storage buckets the page says there is nothing to copy. Files an application keeps in another service, such as its own S3 bucket, are not part of the import and stay where they are. Velte copies the files itself, with nothing else to install. In the cloud project open **Storage → S3 Configuration**. Generate a temporary access key and note its region. The keys can grant broad file access. They are typed on the page, used for the one copy and kept nowhere.

1. In **Import data → Copy Storage files**, enter the cloud S3 region and the two keys, and select **Copy the files**. The PowerShell form of this step is under **Run it from PowerShell instead**.
2. Follow the storage checklist as Velte checks the buckets, copies and verifies files, then records the result. Each file is read from the cloud once, which can incur cloud egress charges, then read back from this project and compared. A file already here is compared and never replaced. The copy names any file that differs, is larger than this project's file size limit, or could not be copied. No files are deleted. Resolve conflicts before retrying.
3. Revoke the temporary cloud S3 keys when finished, including after an interrupted attempt. Verify access to both private and public files. S3 transfers can change object ownership and metadata.

## Before redirecting any real traffic

- Compare row counts, sequence values and access rights. Test logged-out access, sign-in, password recovery, MFA, two different users, private files, database functions and Realtime events. Users need to sign in again.
- Review email auto-confirmation, OAuth providers, callback URLs, custom roles and default grants. Restore required scheduled jobs, webhooks, Edge Functions and secrets separately. Avoid sending duplicate messages or payments during the trial.
- Keep this single-host pilot private. Establish HTTPS, external reachability, tested backups, recovery and monitoring before production use. A loopback URL works only on the same computer.
- For a final migration, pause application writes, background jobs and file uploads. Use a fresh destination and repeat both transfers. Validate the result before changing application URLs and keys in **Connect**. Keep the old deployment available. If you need to switch back after accepting writes, reconcile those changes first.
- If a database step fails before commit, the transaction rolls back. If the connection breaks during commit, inspect the destination before retrying. A failed file copy leaves files that already transferred in place.

See the upstream guides for [database restoration](https://supabase.com/docs/guides/self-hosting/restore-from-platform) and [file transfers](https://supabase.com/docs/guides/self-hosting/copy-from-platform-s3).
