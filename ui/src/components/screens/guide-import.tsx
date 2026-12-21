import { type ReactNode } from "react";
import { Code } from "@/components/rich";
import {
  Bullets,
  P,
  Part,
  Terms,
  Walk,
} from "@/components/screens/guide-parts";

/**
 * How to bring a cloud project into Velte. The Import data page follows the
 * same order and links here, by these ids. docs/import-data.md says the same
 * for someone reading the folder: change them together.
 */
export const IMPORT: { id: string; title: string; body: ReactNode }[] = [
  {
    id: "import",
    title: "Importing from a cloud project",
    body: (
      <>
        <P>
          Import data, in a project&apos;s sidebar, copies a project you have at
          Supabase into a new Velte project: its tables and rows, its access
          rules, its users and, in a second step, its files. Only workspace
          owners see it.
        </P>
        <P>
          It is a one-time copy. The cloud project stays online and is not
          changed. Anything written there after the copy starts is not brought
          over, and no application is switched for you.
        </P>

        <Part>Before you start</Part>
        <Bullets
          items={[
            <>
              Use a new, empty project as the destination. On Import data,
              choose New project. Velte refuses a project that already holds
              data.
            </>,
            <>
              PostgreSQL&apos;s command-line tools must be installed on this
              computer, version 16 or later and at least as new as the cloud
              database. Velte looks in their usual Windows folder and on PATH.
              For another location, set <Code>PG_BIN</Code> to their{" "}
              <Code>bin</Code> folder and start Velte again.
            </>,
            <>
              Import only a project you control and trust. Its functions and
              triggers are copied as they are and can run here.
            </>,
            <>
              Try it first with test data, and keep your own backup of anything
              you cannot lose.
            </>,
            <>
              Keep Velte running until the page says the import has finished.
            </>,
          ]}
        />

        <Part>Copy the database</Part>
        <Walk
          under
          items={[
            {
              title: "Choose the source",
              body: (
                <>
                  In the cloud dashboard open your project, choose Connect, then
                  Session pooler, and copy the URI. The password placeholder can
                  stay in it. The project URL your app uses, such as{" "}
                  <Code>https://your-project.supabase.co</Code>, works too.
                  Paste it under Connection string and choose Use this address.
                  Velte removes any password from it and shows the host it will
                  use. Nothing is contacted yet.
                </>
              ),
            },
            {
              title: "Choose the certificate",
              body: (
                <>
                  In the cloud project&apos;s Database Settings, under SSL
                  Configuration, download the certificate. Choose that file
                  under Database certificate. It proves Velte is talking to your
                  database and nobody else&apos;s. Velte keeps it once it has
                  worked, so you choose it only once.
                </>
              ),
            },
            {
              title: "Check the source",
              body: (
                <>
                  Type the cloud database password and choose Check the source.
                  The password goes only to Velte on this computer, is used for
                  this one import and is kept nowhere.
                </>
              ),
            },
            {
              title: "Read what the check found",
              body: (
                <>
                  The page lists the database version, the schemas, how many
                  tables and sequences they hold, the extensions it will turn on
                  first, and how many sign-in accounts and file buckets the
                  cloud project has. Nothing has been written at this point.
                </>
              ),
            },
            {
              title: "Copy",
              body: (
                <>
                  Choose Copy the database, or Cancel to write nothing. Each
                  step is ticked off as it finishes, and Transfer log shows the
                  detail. The copy is all or nothing: if a step fails, the
                  project is left as it was. When every row count matches, the
                  page says Database imported.
                </>
              ),
            },
          ]}
        />
        <P>
          The account and bucket counts cover only Supabase&apos;s own sign-in
          and storage services. An application that keeps its users in its own
          tables shows no accounts there. Those tables are copied like any
          other.
        </P>
        <P>
          Supabase&apos;s cloud services are often newer than the ones a Velte
          project runs. Where a bucket uses a setting Velte&apos;s Storage does
          not offer yet, such as file versioning or lifecycle rules, the check
          says so and the bucket is copied without it. A setting nobody changed
          is left behind without a word. Sign-in data Velte has no place for
          stops the check by name, before anything is written.
        </P>
        <P>
          If an import ever stops on a fault in Velte itself, the page says what
          kind of fault it was and where. The same is kept in import-faults.log
          in Velte&apos;s data folder, without any of your data in it.
        </P>
        <P>
          You can refresh the page or come back to the project later. A running
          import carries on, and the page picks it up where it is.
        </P>
        <P>
          If you would rather not type the password into a browser, open Run it
          from PowerShell instead on the same page. It gives the same two steps
          as commands, and the password is typed at a hidden prompt.
        </P>

        <Part>What is copied and what is not</Part>
        <Terms
          items={[
            {
              term: "Copied",
              meaning:
                "Tables and their rows, sequences, views, functions, constraints, triggers and access rules. Sign-in accounts with their sign-in methods, so people keep their passwords, and compatible second-step factors. Bucket definitions and storage rules. The list of tables Realtime announces.",
            },
            {
              term: "Left out",
              meaning:
                "Active sessions, so everyone signs in again. Edge Functions, Vault secrets and scheduled jobs. Sign-in provider and email settings. Custom database roles and their passwords. Migration history. The files themselves, which have their own step. Bucket settings Velte's Storage does not offer yet, which the check names.",
            },
            {
              term: "Needs your attention",
              meaning:
                "Foreign tables, PostgreSQL large objects, filtered Realtime publications and column types this database does not have. Refresh materialized views after the copy.",
            },
          ]}
        />
      </>
    ),
  },
  {
    id: "import-files",
    title: "Importing files",
    body: (
      <>
        <P>
          Files kept in Supabase Storage are copied in a separate step on the
          same page, after the database. Files an application keeps somewhere
          else, such as its own S3 bucket, are not part of the import and stay
          where they are. When the cloud project has no buckets, the page says
          there is nothing to copy.
        </P>
        <Walk
          items={[
            {
              title: "Make a temporary key",
              body: (
                <>
                  In the cloud project open Storage, then S3 Configuration.
                  Create an access key and note the region shown there. The key
                  can read every file, so treat it like a password.
                </>
              ),
            },
            {
              title: "Copy the files",
              body: (
                <>
                  Under Copy Storage files, enter the region and the two parts
                  of the key, then choose Copy the files. They are used for this
                  one copy and kept nowhere.
                </>
              ),
            },
            {
              title: "Let Velte verify",
              body: (
                <>
                  Each file is read from the cloud once, written here, read back
                  and compared. A file that is already here is compared and
                  never replaced, and no file is ever deleted. The page names
                  any file that differs, is larger than this project&apos;s size
                  limit, or could not be copied.
                </>
              ),
            },
            {
              title: "Revoke the key",
              body: (
                <>
                  Delete the temporary key in the cloud dashboard when you have
                  finished, even if the copy was interrupted.
                </>
              ),
            },
          ]}
        />
        <P>
          Reading files out of the cloud can add to its bill. A copy that stops
          part way keeps the files it has already brought over, so running it
          again carries on from there.
        </P>
      </>
    ),
  },
  {
    id: "import-after",
    title: "After an import",
    body: (
      <>
        <P>
          A finished import changes nothing for your application. It keeps
          talking to the cloud until you give it the new project&apos;s address
          and keys, which are under Connect. Check the copy first.
        </P>
        <Bullets
          items={[
            <>
              Compare row counts, and read and write as two different users to
              prove the access rules came across.
            </>,
            <>
              Test signing in, password recovery and private files. Everyone has
              to sign in again, because sessions are not copied.
            </>,
            <>
              Set up what was left out: email sending, sign-in providers and
              their redirect addresses, Edge Functions, secrets and scheduled
              jobs.
            </>,
            <>
              The Project URL starts with <Code>http://127.0.0.1</Code> and
              answers on this computer only. An application running anywhere
              else cannot reach it.
            </>,
          ]}
        />

        <Part>Moving for real</Part>
        <P>
          A trial copy goes out of date as the cloud project keeps changing. For
          the final move, stop the application&apos;s writes, background jobs
          and uploads, then import again into a fresh project. Check it, and
          only then change the application&apos;s address and keys. Keep the
          cloud project until you are sure.
        </P>

        <Part>If an import fails</Part>
        <Bullets
          items={[
            <>
              A database step failed: nothing was kept. Read the message beside
              the step, fix the cause and try again.
            </>,
            <>
              The connection dropped during the very last step: look at the
              project&apos;s tables before retrying, because the copy may have
              completed.
            </>,
            <>
              A file copy stopped: the files already brought over stay. Run it
              again.
            </>,
            <>
              The page says it could not find the local tools: check that Velte
              is running on this computer, then choose Retry.
            </>,
          ]}
        />
      </>
    ),
  },
];
