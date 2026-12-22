// Input is piped by the operator or worker. Never print keys or signed URLs.
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { createClient } from "@supabase/supabase-js";

// Every way out says why, on one line the console can show.
const stop = (err) => {
  console.error("SDK check failed: " + (err?.message || String(err)));
  process.exit(1);
};
process.on("uncaughtException", stop);
process.on("unhandledRejection", stop);

const options = {
  auth: {
    persistSession: false,
    autoRefreshToken: false,
    detectSessionInUrl: false,
  },
};
let raw = "";
for await (const chunk of process.stdin) raw += chunk;
const entries = JSON.parse(raw);
assert.ok(entries.length > 0);
const refs = entries.map((e) => new URL(e.url).origin);
assert.equal(
  new Set(refs).size,
  refs.length,
  "Each project needs a distinct origin",
);
const accounts = [],
  files = [],
  subscriptions = [],
  clients = [];
const suffix = randomUUID();
const password = randomUUID() + "Aa7!";
const deadline = (promise, ms, title) =>
  new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error(title)), ms);
    promise.then(
      (x) => {
        clearTimeout(timer);
        resolve(x);
      },
      (err) => {
        clearTimeout(timer);
        reject(err);
      },
    );
  });
function ok(result, label) {
  if (result.error) throw new Error(label);
  return result.data;
}
function subscribed(channel) {
  return deadline(
    new Promise((resolve, reject) =>
      channel.subscribe((status) => {
        if (status === "SUBSCRIBED") resolve();
        if (["TIMED_OUT", "CLOSED", "CHANNEL_ERROR"].includes(status))
          reject(new Error("Realtime subscription failed"));
      }),
    ),
    16000,
    "Realtime subscribe timed out",
  );
}
async function account(e, tag, admin) {
  const app = createClient(e.url, e.key, options);
  clients.push(app);
  const email = tag + "-" + suffix + "@example.test";
  const created = ok(
    await app.auth.signUp({ email, password }),
    "Sign-up failed",
  );
  assert.ok(created.user?.id, "No user was created");
  accounts.push([admin, created.user.id]);
  ok(await app.auth.signOut({ scope: "local" }), "Sign-out failed");
  const { session, user } = ok(
    await app.auth.signInWithPassword({ email, password }),
    "Password sign-in failed",
  );
  assert.ok(session?.access_token, "Missing user session");
  await app.realtime.setAuth(session.access_token);
  return { app, user, session };
}
async function exercise(e, i) {
  const admin = createClient(e.url, e.admin, options);
  clients.push(admin);
  const a = await account(e, "owner" + i, admin);
  const b = await account(e, "peer" + i, admin);
  const delivered = new Set();
  const changes = a.app.channel("changes-" + suffix).on(
    "postgres_changes",
    {
      event: "INSERT",
      schema: "public",
      table: "pilot_jobs",
      filter: "owner_id=eq." + a.user.id,
    },
    (payload) => delivered.add(payload.new.id),
  );
  subscriptions.push([a.app, changes]);
  await subscribed(changes);
  // Realtime begins streaming database changes a few seconds after its first
  // subscriber joins. On a freshly started project a change made inside that
  // window is never delivered, so keep making changes until one arrives.
  const rows = [];
  let row;
  for (let attempt = 0; attempt < 6 && !row; attempt++) {
    rows.push(
      ok(
        await a.app
          .from("pilot_jobs")
          .insert({ title: "Pilot " + suffix })
          .select()
          .single(),
        "Insert failed",
      ),
    );
    for (let waited = 0; waited < 8000 && !row; waited += 100) {
      row = rows.find((r) => delivered.has(r.id));
      if (!row) await new Promise((resolve) => setTimeout(resolve, 100));
    }
  }
  assert.ok(row, "Database change was not delivered");
  const visible = ok(
    await b.app.from("pilot_jobs").select("id").eq("id", row.id),
    "Peer read failed",
  );
  assert.equal(visible.length, 0, "Peer could see another user's job");
  const denied = await b.app
    .from("pilot_jobs")
    .insert({ title: "Peer write", owner_id: a.user.id });
  assert.ok(denied.error, "Peer could write another user's job");
  const storage = a.app.storage.from("pilot-files");
  const path = a.user.id + "/" + suffix + ".txt";
  ok(
    await storage.upload(path, new TextEncoder().encode(row.id), {
      contentType: "text/plain",
    }),
    "Upload failed",
  );
  files.push([admin, path]);
  const blob = ok(await storage.download(path), "Private download failed");
  assert.equal(await blob.text(), row.id);
  assert.ok(
    (await b.app.storage.from("pilot-files").download(path)).error,
    "Private file was visible to a peer",
  );
  const result = ok(
    await a.app.functions.invoke("pilot-status", { body: {} }),
    "Protected function failed",
  );
  assert.equal(result.user_id, a.user.id);
  const privateChannel = a.app.channel("pilot:" + a.user.id, {
    config: { private: true },
  });
  subscriptions.push([a.app, privateChannel]);
  await subscribed(privateChannel);
  return { ...a, row, path };
}
async function blocked(
  target,
  path,
  authorization,
  apiKey = target.key,
  method = "GET",
) {
  const response = await fetch(target.url + path, {
    method,
    headers: { apikey: apiKey, Authorization: "Bearer " + authorization },
    redirect: "manual",
    signal: AbortSignal.timeout(8000),
  });
  if (![400, 401, 403, 404].includes(response.status))
    throw new Error(
      "Unexpected cross-project response for " + path.split("?")[0],
    );
}
let failed = false;
let told = false;
let cleanup = "";
try {
  const apps = [];
  for (const [i, e] of entries.entries()) apps.push(await exercise(e, i));
  for (const [i, source] of entries.entries()) {
    for (const [j, target] of entries.entries()) {
      if (i === j) continue;
      const identity = apps[i];
      await blocked(target, "/auth/v1/user", identity.session.access_token);
      await blocked(
        target,
        "/rest/v1/pilot_jobs?select=id",
        identity.session.access_token,
      );
      await blocked(
        target,
        "/storage/v1/object/authenticated/pilot-files/" + identity.path,
        identity.session.access_token,
      );
      await blocked(
        target,
        "/functions/v1/pilot-status",
        identity.session.access_token,
        target.key,
        "POST",
      );
      await blocked(target, "/rest/v1/pilot_jobs", source.key, source.key);
      const own = ok(
        await apps[j].app
          .from("pilot_jobs")
          .select("id")
          .eq("id", identity.row.id),
        "Target project read failed",
      );
      assert.equal(own.length, 0);
      const client = createClient(target.url, target.key, options);
      clients.push(client);
      await client.realtime.setAuth(identity.session.access_token);
      const channel = client.channel("pilot:" + identity.user.id, {
        config: { private: true },
      });
      subscriptions.push([client, channel]);
      const rejected = await deadline(
        new Promise((resolve) =>
          channel.subscribe((status, reason) => {
            if (status === "SUBSCRIBED") resolve(false);
            if (status === "CHANNEL_ERROR") resolve(Boolean(reason));
          }),
        ),
        15000,
        "Cross-project channel denial was not confirmed",
      );
      assert.ok(rejected, "Foreign realtime token was accepted");
      await blocked(target, "/", identity.session.access_token);
      const otherStudio = await fetch(target.url + "/", {
        headers: {
          Authorization:
            "Basic " +
            Buffer.from(source.studioUser + ":" + source.studioPass).toString(
              "base64",
            ),
        },
        redirect: "manual",
        signal: AbortSignal.timeout(8000),
      });
      assert.ok(
        [401, 403].includes(otherStudio.status),
        "Foreign Studio credentials were accepted",
      );
    }
  }
  console.log("SDK checks passed for " + entries.length + " project(s).");
} catch (err) {
  console.error("SDK check failed: " + err.message);
  failed = true;
  told = true;
} finally {
  for (const [client, ch] of subscriptions)
    await client.removeChannel(ch).catch(() => {});
  for (const [admin, path] of files)
    try {
      ok(
        await admin.storage.from("pilot-files").remove([path]),
        "File cleanup failed",
      );
    } catch (err) {
      failed = true;
      cleanup ||= err.message;
    }
  for (const [admin, id] of accounts)
    try {
      ok(await admin.auth.admin.deleteUser(id), "User cleanup failed");
    } catch (err) {
      failed = true;
      cleanup ||= err.message;
    }
  for (const client of clients) client.realtime.disconnect();
  if (failed && !told)
    console.error("SDK check failed: " + (cleanup || "unknown") + " after the checks passed");
  if (failed) process.exitCode = 1;
}
