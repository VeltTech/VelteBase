"use strict";
(async () => {
  const ref = location.pathname.split("/").filter(Boolean).pop();
  const $ = (s) => document.querySelector(s);
  const message = (t) => ($("#message").textContent = t);
  const response = await fetch("/api/projects/" + encodeURIComponent(ref));
  if (!response.ok)
    throw Error("Sign in to the project console to open this demo.");
  const project = await response.json();
  if (!project.connection)
    throw Error("The project must pass its service checks first.");
  $("#name").textContent = project.name;
  const client = window.supabase.createClient(
    project.connection.url,
    project.connection.anonKey,
    { auth: { persistSession: false, detectSessionInUrl: false } },
  );
  let user, channel;
  function checked(result) {
    if (result.error) throw result.error;
    return result.data;
  }
  function run(fn) {
    return async (event) => {
      event?.preventDefault();
      try {
        await fn(event);
      } catch (e) {
        message(e.message);
      }
    };
  }
  async function jobs() {
    const rows = checked(
      await client.from("pilot_jobs").select("id,title").order("title"),
    );
    $("#jobs").replaceChildren(
      ...rows.map((r) => {
        const el = document.createElement("li");
        el.textContent = r.title;
        return el;
      }),
    );
  }
  async function files() {
    const bucket = client.storage.from("pilot-files");
    const rows = checked(await bucket.list(user.id));
    $("#files").replaceChildren(
      ...rows.map((r) => {
        const li = document.createElement("li");
        const b = document.createElement("button");
        b.className = "soft";
        b.textContent = r.name;
        b.onclick = run(async () => {
          const blob = checked(await bucket.download(user.id + "/" + r.name));
          const a = document.createElement("a");
          const link = URL.createObjectURL(blob);
          a.href = link;
          a.download = r.name;
          a.click();
          setTimeout(() => URL.revokeObjectURL(link), 30000);
        });
        li.append(b);
        return li;
      }),
    );
  }
  $("#auth form").onsubmit = run(async (e) => {
    const fields = Object.fromEntries(new FormData(e.target));
    const result =
      e.submitter?.value === "signup"
        ? await client.auth.signUp(fields)
        : await client.auth.signInWithPassword(fields);
    const auth = checked(result);
    if (!auth.session) {
      message("Check your email to confirm the account, then sign in.");
      return;
    }
    user = auth.user;
    $("#work").hidden = false;
    $("#auth").hidden = true;
    await client.realtime.setAuth(auth.session.access_token);
    channel = client
      .channel("demo-" + crypto.randomUUID())
      .on(
        "postgres_changes",
        {
          event: "*",
          schema: "public",
          table: "pilot_jobs",
          filter: "owner_id=eq." + user.id,
        },
        () => jobs().catch((e) => message(e.message)),
      )
      .subscribe();
    await Promise.all([jobs(), files()]);
    message("Signed in as " + user.email);
  });
  $("#add").onsubmit = run(async (e) => {
    checked(
      await client
        .from("pilot_jobs")
        .insert({ title: e.target.elements.title.value }),
    );
    e.target.reset();
    await jobs();
    message("Job saved.");
  });
  $("#upload").onsubmit = run(async (e) => {
    const file = e.target.elements.file.files[0];
    checked(
      await client.storage
        .from("pilot-files")
        .upload(user.id + "/" + crypto.randomUUID() + "-" + file.name, file),
    );
    e.target.reset();
    await files();
    message("Private file uploaded.");
  });
  $("#invoke").onclick = run(async () => {
    const r = checked(
      await client.functions.invoke("pilot-status", { body: {} }),
    );
    message("Function returned " + r.status + " for " + r.user_id);
  });
  $("#leave").onclick = run(async () => {
    if (channel) await client.removeChannel(channel);
    checked(await client.auth.signOut({ scope: "local" }));
    location.reload();
  });
})().catch((e) => {
  document.querySelector("#message").textContent = e.message;
});
