# velte-client

The client library for applications that use a Velte project: tables, sign-in,
files, functions and live changes. It needs nothing else installed.

Install it from your Velte console. The exact command, with your console's
address, is on the project's **Connect** screen under **App code**.

```js
import { createClient } from "velte-client";

const velte = createClient(process.env.VELTE_URL, process.env.VELTE_KEY);

const { data, error } = await velte.from("tasks").select("*").limit(5);
```

`VELTE_URL` is the Project URL and `VELTE_KEY` the publishable key, both from
Connect. The publishable key is safe in a browser; what it may read and change
is decided by the access rules on your tables.

| To do this | Use |
| --- | --- |
| Read and change rows | `velte.from("table")` with `select`, `insert`, `update`, `upsert`, `delete` |
| Call a database function | `velte.rpc("name", { argument: value })` |
| Sign people in | `velte.auth.signUp`, `signInWithPassword`, `getUser`, `signOut` |
| Store files | `velte.storage.from("bucket")` with `upload`, `download`, `list`, `remove`, `createSignedUrl` |
| Call an Edge Function | `velte.functions.invoke("name", { body })` |
| Hear about changes | `velte.channel("name").on("postgres_changes", …).subscribe()` |

Every call answers with `{ data, error }`; check `error` before using `data`.

Works in browsers and in Node.js 20 or newer. Live changes in Node.js older
than 22 also need the `ws` package.

This package is built from open-source client software, which is bundled
inside it. The notices of that software are in `LICENSE`.
