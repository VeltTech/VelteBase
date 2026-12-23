# Moving a live app from Supabase cloud to a Velte project

The checklist used to move nexuscorporateshub.com onto Velte. Do every step, in
this order, for each app.

## Why an app can sign in and then loop

An app usually has two parts that each hold the database address:

| Part | Where the address lives | Changes when |
|---|---|---|
| Server (API, server code) | an env file on the server, read at start | you edit the file and restart |
| Website (the code that runs in the browser) | written into the built files | the website is **built again** |

Next.js writes every `NEXT_PUBLIC_*` value into the website when it is built
(`next build`). Vite does the same with `VITE_*`, Create React App with
`REACT_APP_*`, Expo with `EXPO_PUBLIC_*`. Editing env files on the server and
restarting changes the server part only.

If only the server part moves, people sign in at the cloud project, the server
asks Velte about that session, Velte rejects it (it did not issue it), the app
thinks nobody is signed in and sends people to the login page, which sees the
cloud session and sends them back. The browser reports "redirected you too many
times". Velte's gateway log shows it: `GET /auth/v1/user 403` and no
`POST /auth/v1/token`.

## 1. Bring the data over

In Velte: **Import data** for the project, then **Copy the files** for Storage.
Check the users arrived: Velte's Authentication > Users, or
`select count(*) from auth.users;`. Passwords and multi-factor settings come
with them, so people keep their sign-in.

## 1b. Expose the same schemas to the Data API

If the app keeps tables or functions outside `public` (Nexus uses `carriage`,
`fleet`, `capital`, `industrial` and `payroll`), the Data API must serve those
schemas, as the cloud project's "Exposed schemas" setting did. The list is in
the app's `supabase/config.toml` under `[api] schemas`. Without it every call
into those schemas fails with `PGRST106 Invalid schema` (status 406, which the
app shows as "Something went wrong").

The Velte setting is `PGRST_DB_SCHEMAS` in the project's `.env`, for example
`public,graphql_public,carriage,fleet,capital,industrial,payroll`, followed by
recreating the project's `rest` service.

## 1c. Check what older imports left out

The import now carries all of these. An import made before that fix needs them
checked by hand in the Velte project:

- **Column-level grants.** Apps often let signed-in users update only some
  columns (`grant update (full_name, ...) on public.user_profiles to
  authenticated`). Older imports lost them, and the app then gets `403` on those
  updates. Compare the migrations with `has_column_privilege(...)` and re-run any
  missing `grant ... (columns)`.
- **Default privileges.** The cloud may keep tables a later migration adds closed
  to `anon` and `authenticated`. A new Velte project opens them by default. Compare
  `pg_default_acl` for role `postgres` on both sides.
- **Vault secrets.** Functions that read a key with `vault.decrypted_secrets`
  stop with an error when the key is missing. Add each named secret in Studio,
  Vault, with the same name. A secret holding the cloud project's address gets
  the Velte project's address. **Unnamed secrets** are values the app saved
  itself (card, account or tax numbers) and finds by the id in its own rows.
  They cannot be re-added by hand with the same id: save each value again
  through the app, or import into a fresh project, which now keeps the ids.
  To list the rows pointing at a missing secret, look for columns ending in
  `secret_id` whose value has no row in `vault.secrets`.
- **Scheduled jobs (pg_cron).** Turn on `pg_cron` and schedule the same jobs
  (`select jobname, schedule, command, active from cron.job` on the cloud).
- **Function bodies written on Windows** lost their CR characters. This changes
  nothing a function does unless a CR sits inside a text value it returns.

## 2. Set the project's sign-in addresses

In Velte, Authentication > **URL Configuration**:

- **Site URL**: the app's address, for example `https://nexuscorporateshub.com`.
- **Redirect URLs**: `https://nexuscorporateshub.com/**` (and any other address
  the app sends people back to).

Without these, links in reset-password, invite and confirmation emails go to the
Velte address instead of the app.

Authentication > **Emails**: give the project a real mail server (SMTP). A new
project sends to Velte's test mailbox, so no real email leaves.

## 3. Edge Functions and scheduled jobs

Deploy each of the app's functions to the Velte project (Edge Functions page or
the CLI against the project's address). The import copies pg_cron jobs and every vault
secret with its id, named or not, and points a secret that holds the cloud address at the Velte project.
Jobs, triggers or functions that write the cloud address into their own text
must be changed to the Velte address by hand.

## 4. Find every place the app holds the address

Search the app's code and deploy workflow for `SUPABASE_URL`, `supabase.co`,
`PUBLISHABLE_KEY`, `ANON_KEY` and `SECRET_KEY`/`SERVICE_ROLE`. For each, note
whether it is a **server** value (env file) or a **build** value
(`NEXT_PUBLIC_*` and the like). In a GitHub-deployed app both usually come from
the repository's environment variables and secrets.

Values from Velte (Connect dialog, or `manage.py connection` on the server):

| App setting | Velte value |
|---|---|
| `SUPABASE_URL` / `NEXT_PUBLIC_SUPABASE_URL` | `https://<ref>.database.macsak.ca` |
| publishable / anon key | the project's publishable key |
| secret / service-role key | the project's secret key (server only, never a build value) |
| database URL (if the app uses one) | from the Connect dialog |

## 5. Change the server values, then rebuild the website

1. Server env file: the address, publishable key and secret key.
2. Build the website again with the `NEXT_PUBLIC_*` (or `VITE_*` ...) values set
   to Velte's address and publishable key.
3. Put the new build in place and restart both parts.

For a GitHub-deployed app the clean way is: change the repository's
environment variables/secrets (step 4), then run the deploy. The deploy then
writes the env file and builds the website with the same values, and the next
push does not put the cloud values back.

Check the deploy workflow for steps that still talk to the cloud project
(`supabase db push`, `supabase functions deploy`, `--project-ref`): they keep
changing the cloud project, not Velte, until they are changed or skipped.

## 6. Check it

- Open the site's JavaScript in the browser (DevTools > Sources, or search a
  file under `/_next/static/`): it must contain the Velte address and no
  `supabase.co`.
- DevTools > Network while signing in: the request is
  `POST https://<ref>.database.macsak.ca/auth/v1/token`.
- Velte's gateway log for the project: `POST /auth/v1/token 200`, then
  `GET /auth/v1/user 200` from the server part.
- Click through the pages that read data, upload a file, and trigger an email.

## Going back

Keep the previous build. Putting it back, with the old env file, returns the app
to the cloud project at once.
