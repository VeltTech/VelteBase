"use strict";
const view = document.querySelector("#view");
const dialog = document.querySelector("#create");
const form = document.querySelector("#project-form");
let member,
  screen = "projects",
  selected = null,
  anchor = "",
  allProjects = [],
  filter = "",
  stateFilter = "";
let revision = 0,
  timer,
  requestKey,
  submittedName,
  painted = null,
  unreachable = false,
  ticks = 0;

/* ---------- Shared vocabulary: the same words on every screen ---------- */

const STATES = {
  queued: {
    label: "Queued",
    plural: "queued",
    meaning:
      "The request is saved and waiting for the worker. Nothing has been built yet.",
  },
  provisioning: {
    label: "Provisioning",
    plural: "provisioning",
    meaning:
      "Velte is building the project. The project page shows which step it is on.",
  },
  ready: {
    label: "Ready",
    plural: "ready",
    meaning:
      "Every service check passed. Applications can connect and the sample app opens.",
  },
  failed: {
    label: "Failed",
    plural: "failed",
    meaning:
      "A step did not pass. The project page shows the reason, what to try and a retry button.",
  },
};

// `match` is the exact progress message the worker records for each step.
const STAGES = [
  {
    match: "Checking the local Docker engine",
    name: "Check the Docker engine",
    about:
      "Confirms Docker Desktop is running on this computer and that Velte is allowed to use it.",
  },
  {
    match: "Fetching the pinned Supabase project template",
    name: "Fetch the Supabase template",
    about:
      "Downloads the exact Supabase release every project is built from. This is only needed once per computer.",
    optional: true,
  },
  {
    match: "Configuring the isolated Supabase project",
    name: "Configure the project",
    about:
      "Generates this project's own keys, passwords, ports and storage, so nothing is shared with any other project.",
  },
  {
    match: "Starting project containers",
    name: "Start the services",
    about:
      "Starts the database, sign-in, file storage, realtime and functions services, then waits until each one reports healthy. The first start can take several minutes while Docker downloads them.",
  },
  {
    match: "Applying database and storage policies",
    name: "Apply the access rules",
    about:
      "Creates the sample tables and the rules that keep each signed-in user's rows and files private to them.",
  },
  {
    match: "Verifying authentication, SQL, storage, realtime and functions",
    name: "Run the service checks",
    about:
      "Signs up a test user and exercises sign-in, row ownership, file access, realtime and a function from end to end. A project only becomes Ready when all of it passes.",
  },
];
const REQUESTS = ["Project requested", "Retry requested"];
const PASSED = "All project service checks passed";
const PAIR_OK = "Two-project SDK isolation verified";
const PAIR_FAILED = /^Two-project SDK isolation check failed/;
const PAIR_STAGE = {
  name: "Check isolation between the two pilot projects",
  about:
    "Runs both pilot projects side by side and confirms that neither one accepts the other's keys, users or files.",
};

const ROLES = {
  owner: {
    label: "Owner",
    can: "Sees every project in the workspace. Creates and retries projects, reads connection details, opens the sample app and can request Studio access.",
  },
  developer: {
    label: "Developer",
    can: "Creates projects, and works with the ones they created or were granted. Reads connection details and opens the sample app. Studio access stays with owners.",
  },
  viewer: {
    label: "Viewer",
    can: "Sees the status and activity of projects they were granted. Cannot create or retry projects, and cannot read connection details.",
  },
};

/* ---------- Small helpers ---------- */

const escapeHTML = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const ICONS = {
  done: '<path d="M3.5 8.6l3 3 6-7.2"/>',
  failed: '<path d="M4.2 4.2l7.6 7.6M11.8 4.2l-7.6 7.6"/>',
  skipped: '<path d="M4 8h8"/>',
};
const icon = (name) =>
  '<svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' +
  ICONS[name] +
  "</svg>";
const dayFormat = new Intl.DateTimeFormat(undefined, {
  day: "numeric",
  month: "long",
  year: "numeric",
});
const timeFormat = new Intl.DateTimeFormat(undefined, {
  hour: "numeric",
  minute: "2-digit",
});
const sameDay = (a, b) => a.toDateString() === b.toDateString();
function dayName(date) {
  const today = new Date();
  const yesterday = new Date();
  yesterday.setDate(today.getDate() - 1);
  if (sameDay(date, today)) return "Today";
  if (sameDay(date, yesterday)) return "Yesterday";
  return dayFormat.format(date);
}
const validDate = (value) => {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? null : date;
};
function moment(value) {
  const date = validDate(value);
  if (!date) return escapeHTML(value);
  const day = dayName(date);
  return (
    (day === "Today" || day === "Yesterday" ? day.toLowerCase() : "on " + day) +
    " at " +
    timeFormat.format(date)
  );
}
const copyButton = (value, what) =>
  '<button type="button" class="copy" data-copy="' +
  escapeHTML(value) +
  '" aria-label="Copy ' +
  escapeHTML(what) +
  '">Copy</button>';
const command = (text) =>
  '<div class="command"><pre><code>' +
  escapeHTML(text) +
  "</code></pre>" +
  copyButton(text, "command") +
  "</div>";

async function api(path, method = "GET", data, headers = {}) {
  const opts = { method, headers: { ...headers }, credentials: "same-origin" };
  if (method === "POST") {
    Object.assign(opts.headers, {
      "Content-Type": "application/json",
      "X-CSRF-Token": member?.csrf || "",
    });
    opts.body = JSON.stringify(data || {});
  }
  let r;
  try {
    r = await fetch("/api/" + path, opts);
  } catch {
    throw new Error(
      "Velte is not answering. Check that its window is still open on this computer.",
    );
  }
  if (r.status === 401 && path !== "login") {
    signIn();
    throw new Error("Sign in to your workspace.");
  }
  const body = await r.json();
  if (!r.ok) {
    const failure = new Error(body.error || "Request failed.");
    failure.status = r.status;
    throw failure;
  }
  return body;
}
function notice(value) {
  const box = document.querySelector("#toast");
  box.textContent = value;
  box.hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => (box.hidden = true), 4500);
}
function showMember() {
  const who = document.querySelector("#who");
  who.replaceChildren();
  if (!member) return;
  const org = document.createElement("b");
  org.textContent = member.organization;
  const mail = document.createElement("span");
  mail.textContent = member.email;
  who.append(org, mail);
}

/* ---------- Navigation: the address bar is the source of truth ---------- */

function readRoute() {
  const parts = location.hash
    .replace(/^#\/?/, "")
    .split("/")
    .filter(Boolean);
  screen = ["workspace", "guide"].includes(parts[0]) ? parts[0] : "projects";
  selected = screen === "projects" && parts[1] ? parts[1] : null;
  anchor = screen === "guide" ? parts[1] || "" : "";
}
function settle(top) {
  if (screen === "guide" && anchor) {
    const target = document.getElementById("guide-" + anchor);
    if (target) return target.scrollIntoView();
  }
  if (top) window.scrollTo(0, 0);
}
function show(top = true) {
  return refresh()
    .then(() => settle(top))
    .catch((e) => notice(e.message));
}
function go(path) {
  const target = "#/" + path;
  if (location.hash === target) show();
  else location.hash = target;
}
window.addEventListener("hashchange", () => {
  if (!member) return;
  const before = screen + "/" + (selected || "");
  readRoute();
  const moved = before !== screen + "/" + (selected || "");
  if (!moved && screen === "guide" && view.querySelector(".guide"))
    return settle(false);
  show(moved);
});

function signIn() {
  revision++;
  member = null;
  painted = null;
  if (dialog.open) dialog.close();
  showMember();
  view.replaceChildren(
    document.querySelector("#login").content.cloneNode(true),
  );
  const login = view.querySelector("form");
  login.onsubmit = async (e) => {
    e.preventDefault();
    const b = login.querySelector("button");
    b.disabled = true;
    try {
      await api("login", "POST", Object.fromEntries(new FormData(login)));
      await start();
    } catch (err) {
      login.querySelector(".err").textContent = err.message;
    } finally {
      b.disabled = false;
    }
  };
}

/* ---------- Page furniture ---------- */

const badge = (state) =>
  '<span class="badge ' +
  escapeHTML(state) +
  '">' +
  escapeHTML(STATES[state]?.label || state) +
  "</span>";
const title = (name, action = "") =>
  '<div class="title"><h1>' + escapeHTML(name) + "</h1>" + action + "</div>";
const PAGES = [
  ["projects", "Projects"],
  ["workspace", "Workspace settings"],
  ["guide", "Guide"],
];
function frame(page, width = "") {
  view.innerHTML =
    '<div class="shell"><nav class="side" aria-label="Console">' +
    PAGES.map(
      ([id, label]) =>
        '<button data-page="' +
        id +
        '"' +
        (screen === id ? ' class="current" aria-current="page"' : "") +
        ">" +
        label +
        "</button>",
    ).join("") +
    '<button class="logout">Sign out</button></nav><section id="page" class="' +
    width +
    '">' +
    page +
    "</section></div>";
  view
    .querySelectorAll("[data-page]")
    .forEach((b) => (b.onclick = () => go(b.dataset.page)));
  view.querySelector(".logout").onclick = async () => {
    try {
      await api("logout", "POST");
      history.replaceState(null, "", location.pathname);
      signIn();
    } catch (e) {
      notice(e.message);
    }
  };
}

/* ---------- Projects list ---------- */

function summary() {
  if (!allProjects.length) return "";
  const counts = Object.keys(STATES)
    .map((s) => [allProjects.filter((p) => p.state === s).length, s])
    .filter(([n]) => n)
    .map(([n, s]) => n + " " + STATES[s].plural);
  return (
    allProjects.length +
    (allProjects.length === 1 ? " project: " : " projects: ") +
    counts.join(", ") +
    "."
  );
}
function paintCards() {
  const list = view.querySelector(".cards");
  if (!list) return;
  const total = view.querySelector(".summary");
  if (total) total.textContent = summary();
  const shown = allProjects.filter(
    (p) =>
      p.name.toLowerCase().includes(filter.toLowerCase()) &&
      (!stateFilter || p.state === stateFilter),
  );
  let empty;
  if (allProjects.length)
    empty =
      "<h2>No projects match</h2><p>Clear the search or choose “All statuses” to see every project.</p>";
  else if (member.role === "viewer")
    empty =
      "<h2>No projects shared with you yet</h2><p>Projects appear here once an owner grants your account access.</p>";
  else
    empty =
      '<h2>No projects yet</h2><p>A project is a private backend of its own: a PostgreSQL database, user sign-in, file storage and functions. Creating one takes a name and a few minutes.</p><button type="button" id="first">Create your first project</button>';
  list.innerHTML = shown.length
    ? shown
        .map((p) => {
          const created = validDate(p.created);
          return (
            '<button class="card" data-ref="' +
            escapeHTML(p.ref) +
            '"><span class="card-top"><h2>' +
            escapeHTML(p.name) +
            "</h2>" +
            badge(p.state) +
            '</span><span class="card-step">' +
            escapeHTML(p.step) +
            '</span><small class="card-foot">' +
            (created
              ? "Created " + escapeHTML(dayFormat.format(created))
              : escapeHTML(p.region)) +
            "</small></button>"
          );
        })
        .join("")
    : '<div class="empty">' + empty + "</div>";
  list
    .querySelectorAll("[data-ref]")
    .forEach((b) => (b.onclick = () => go("projects/" + b.dataset.ref)));
  const first = list.querySelector("#first");
  if (first) first.onclick = openCreate;
}
function openCreate() {
  requestKey = crypto.randomUUID();
  submittedName = null;
  form.reset();
  form.querySelector(".err").textContent = "";
  dialog.showModal();
}
function projectList() {
  const add =
    member.role !== "viewer" ? '<button id="new">+ New project</button>' : "";
  frame(
    title("Projects", add) +
      '<p class="lede">Each project is a separate Supabase backend running on this computer. Open one to see its status, how to connect to it and what has happened to it.</p>' +
      '<div class="tools"><input id="search" type="search" aria-label="Search projects" placeholder="Search by name"><select id="status" aria-label="Project status"><option value="">All statuses</option>' +
      Object.keys(STATES)
        .map(
          (s) => '<option value="' + s + '">' + STATES[s].label + "</option>",
        )
        .join("") +
      '</select><p class="summary"></p></div><div class="cards"></div>',
  );
  const search = view.querySelector("#search");
  search.value = filter;
  search.oninput = () => {
    filter = search.value;
    paintCards();
  };
  const select = view.querySelector("#status");
  select.value = stateFilter;
  select.onchange = () => {
    stateFilter = select.value;
    paintCards();
  };
  const addButton = view.querySelector("#new");
  if (addButton) addButton.onclick = openCreate;
  paintCards();
}

/* ---------- Project page ---------- */

function progress(p) {
  const chrono = [...p.events].reverse();
  let from = 0;
  chrono.forEach((e, i) => {
    if (REQUESTS.includes(e.message)) from = i;
  });
  const attempt = chrono.slice(from).map((e) => e.message);
  const seen = STAGES.map((s) => attempt.includes(s.match));
  const reached = seen.lastIndexOf(true);
  const passed = p.state === "ready" || attempt.includes(PASSED);
  const steps = STAGES.map((s, i) => {
    let status = "pending";
    if (passed || i < reached)
      status = seen[i] || !s.optional ? "done" : "skipped";
    else if (i === reached)
      status =
        p.state === "failed"
          ? "failed"
          : p.state === "provisioning"
            ? "active"
            : "pending";
    return { ...s, status };
  });
  const pair = attempt.includes(PAIR_OK)
    ? "done"
    : attempt.some((m) => PAIR_FAILED.test(m))
      ? "failed"
      : null;
  if (pair) steps.push({ ...PAIR_STAGE, status: pair });
  const position = (status) => steps.findIndex((s) => s.status === status);
  return { steps, active: position("active"), failed: position("failed") };
}
function advice(step, ref) {
  const folder = "<code>.velte/projects/" + escapeHTML(ref) + "/</code>";
  const inspect =
    "Open a terminal in " +
    folder +
    " and run <code>docker compose -f compose.yml ps</code> to see which service is unhealthy.";
  const rules = [
    [
      /Docker engine unavailable/,
      [
        "Start Docker Desktop and wait until it reports that the engine is running.",
        "Run Velte from the same Windows account that can run <code>docker info</code> successfully.",
      ],
    ],
    [
      /Docker context/,
      [
        "Switch Docker to a context on this computer, such as <code>default</code> or <code>desktop-linux</code>. This pilot does not use remote engines.",
      ],
    ],
    [
      /fetch the pinned|distribution|Supabase template/,
      [
        "Check this computer's internet connection. The template is downloaded from GitHub, and Git must be installed.",
        "To download it ahead of time, run <code>python manage.py prepare</code> in the Velte folder.",
      ],
    ],
    [
      /rejected the project configuration/,
      [
        "Update Docker Desktop so that Docker Compose v2 is available, then retry.",
      ],
    ],
    [
      /services did not start/,
      [
        inspect,
        "If another program is using this project's ports, close it or free the port.",
        "The first start downloads several large images. On a slow connection, a retry often finishes the job.",
      ],
    ],
    [
      /migration failed/,
      [
        "Open a terminal in " +
          folder +
          " and run <code>docker compose -f compose.yml logs db</code> to read the database's own error.",
      ],
    ],
    [/Studio|gateway/, [inspect]],
    [
      /SDK check failed\. Install/,
      [
        "Run <code>npm ci --ignore-scripts</code> in the Velte folder so the Supabase SDK is installed, and confirm <code>node --version</code> reports 22 or newer.",
        "If the services only just started, give them a minute to settle before retrying.",
      ],
    ],
    [
      /isolation check failed/,
      [
        "Open both pilot projects and make sure each one passed its own service checks.",
        "Run <code>python manage.py check</code> in the Velte folder to repeat the check and read its output.",
      ],
    ],
    [
      /interrupted/,
      [
        "Make sure Docker Desktop is running and the Velte window stayed open, then retry.",
      ],
    ],
  ];
  return (rules.find(([pattern]) => pattern.test(step)) || [0, [inspect]])[1];
}
function statusBand(p, prog) {
  const canAct = member.role !== "viewer";
  const step = escapeHTML(p.step);
  let head, body;
  if (p.state === "ready") {
    const last = p.events.find((e) => [PASSED, PAIR_OK].includes(e.message));
    head = "This project is running";
    body =
      "<p>Every service check passed" +
      (last ? " " + moment(last.time) : "") +
      ". " +
      (canAct
        ? "Applications can connect with the details below."
        : "Applications can connect to it.") +
      "</p>" +
      (p.step === PAIR_OK
        ? "<p>Isolation is verified too: this project and the other pilot project reject each other's keys, users and files.</p>"
        : "");
  } else if (p.state === "provisioning") {
    const current = prog.steps[prog.active];
    head = current
      ? "Step " +
        (prog.active + 1) +
        " of " +
        STAGES.length +
        ": " +
        current.name
      : "Provisioning has started";
    body =
      '<p class="reason">' +
      (current ? escapeHTML(current.about) : step) +
      "</p><p>This page updates on its own. Keep the Velte window open until the project is Ready.</p>";
  } else if (p.state === "queued") {
    head = step;
    body =
      "<p>The request is saved. The worker builds one project at a time and starts this one as soon as it is free. This page updates on its own.</p>";
  } else {
    const stopped = prog.steps[prog.failed];
    head = !stopped
      ? "Provisioning stopped"
      : prog.failed < STAGES.length
        ? "Provisioning stopped at step " +
          (prog.failed + 1) +
          ": " +
          stopped.name
        : "The two-project isolation check did not pass";
    body =
      '<p class="reason">' +
      step +
      "</p><h3>What to try</h3><ul>" +
      advice(p.step, p.ref)
        .map((line) => "<li>" + line + "</li>")
        .join("") +
      "</ul>" +
      (canAct
        ? '<div class="actions"><button id="retry">Retry provisioning</button><span class="aside">A retry keeps this project\'s keys and data.</span></div>'
        : "<p>Your role cannot retry. Ask an owner or developer of this project to do it.</p>");
  }
  return (
    '<section class="status ' +
    escapeHTML(p.state) +
    '" role="status"><h2>' +
    head +
    "</h2>" +
    body +
    "</section>"
  );
}
const STEP_WORDS = {
  done: "Done",
  active: "In progress",
  failed: "Did not pass",
  skipped: "Not needed this time",
  pending: "Not started",
};
function stepList(prog) {
  return (
    '<ol class="steps">' +
    prog.steps
      .map(
        (s, i) =>
          '<li class="' +
          s.status +
          '"><span class="marker">' +
          (ICONS[s.status] ? icon(s.status) : i + 1) +
          '</span><div><h3>' +
          escapeHTML(s.name) +
          ' <span class="step-state">' +
          STEP_WORDS[s.status] +
          "</span></h3><p>" +
          escapeHTML(s.about) +
          "</p></div></li>",
      )
      .join("") +
    "</ol>"
  );
}
function stepsSection(p, prog) {
  if (p.state !== "ready")
    return (
      '<section class="sheet"><h2>Provisioning steps</h2><p class="about">Velte builds every project the same way, in this order.</p>' +
      stepList(prog) +
      "</section>"
    );
  return (
    '<section class="sheet"><details class="fold"><summary>See the ' +
    prog.steps.length +
    " provisioning steps this project passed</summary>" +
    stepList(prog) +
    "</details></section>"
  );
}
const fact = (label, hint, value) =>
  '<div class="fact"><dt>' +
  label +
  "<small>" +
  hint +
  "</small></dt><dd>" +
  value +
  "</dd></div>";
function connectionSection(p) {
  if (!p.connection) {
    const why =
      p.state !== "ready"
        ? "The project URL and client key appear here as soon as the project is Ready."
        : "Your role can see this project's status and activity, but not its connection details.";
    return (
      '<section class="sheet"><h2>Connect your application</h2><p class="about">' +
      why +
      "</p></section>"
    );
  }
  const c = p.connection;
  const snippet =
    'import { createClient } from "@supabase/supabase-js";\n\nconst supabase = createClient(\n  "' +
    c.url +
    '",\n  "' +
    c.anonKey +
    '",\n);';
  return (
    '<section class="sheet"><h2>Connect your application</h2><p class="about">These three values belong to this project only. No other project accepts them.</p><dl class="facts">' +
    fact(
      "Project URL",
      "The address your application talks to. Sign-in, data, files and functions all go through it.",
      "<code>" +
        escapeHTML(c.url) +
        "</code>" +
        copyButton(c.url, "project URL"),
    ) +
    fact(
      "Client key",
      "Identifies your application to this project. It is meant for browser and mobile code: the access rules decide what each signed-in user can reach.",
      '<code class="long">' +
        escapeHTML(c.anonKey) +
        "</code>" +
        copyButton(c.anonKey, "client key"),
    ) +
    fact(
      "Session pool port",
      "For direct PostgreSQL connections on 127.0.0.1, such as psql, migrations or an ORM.",
      "<code>" +
        escapeHTML(c.poolPort) +
        "</code>" +
        copyButton(c.poolPort, "session pool port"),
    ) +
    '</dl><h3>In JavaScript</h3><div class="command"><pre><code>' +
    escapeHTML(snippet) +
    "</code></pre>" +
    copyButton(snippet, "JavaScript example") +
    '</div><h3>Try it without writing code</h3><p class="about">The sample app signs up a test user against this project, saves a row, uploads a private file and calls a function. Use made-up details; application accounts are separate from your workspace sign-in.</p><div class="actions"><a class="link" target="_blank" rel="noreferrer" href="/demo/' +
    escapeHTML(p.ref) +
    '">Open sample app</a></div>' +
    (member.role === "owner"
      ? '<h3>Database dashboard</h3><p class="about">Studio is Supabase\'s own dashboard for browsing tables, users and files. It has a separate sign-in for each project, available to workspace owners.</p><div class="actions"><button id="studio" class="soft">Studio access</button></div><div id="access"></div>'
      : "") +
    "</section>"
  );
}
function activitySection(p) {
  const chrono = [...p.events].reverse();
  const kinds = new Map();
  chrono.forEach((e, i) => {
    let kind = "";
    if (e.message === PASSED || e.message === PAIR_OK) kind = "good";
    else if (
      chrono[i + 1]?.message === "Retry requested" ||
      (p.state === "failed" && i === chrono.length - 1)
    )
      kind = "bad";
    kinds.set(e, kind);
  });
  const days = [];
  for (const e of p.events) {
    const date = validDate(e.time);
    const day = date ? dayName(date) : "Earlier";
    if (!days.length || days[days.length - 1].day !== day)
      days.push({ day, rows: [] });
    days[days.length - 1].rows.push(
      '<li class="' +
        kinds.get(e) +
        '"><time datetime="' +
        escapeHTML(e.time) +
        '">' +
        escapeHTML(date ? timeFormat.format(date) : e.time) +
        "</time><span>" +
        escapeHTML(e.message) +
        "</span></li>",
    );
  }
  return (
    '<section class="sheet"><h2>Project activity</h2><p class="about">Everything that has happened to this project, newest first.' +
    (p.events.length >= 30 ? " Showing the latest 30 entries." : "") +
    "</p>" +
    days
      .map(
        (d) =>
          '<h3 class="day">' +
          escapeHTML(d.day) +
          '</h3><ul class="history">' +
          d.rows.join("") +
          "</ul>",
      )
      .join("") +
    "</section>"
  );
}
function detail(p) {
  const prog = progress(p);
  const created = validDate(p.created);
  frame(
    '<button class="breadcrumb" id="back">← Projects</button>' +
      title(p.name, badge(p.state)) +
      statusBand(p, prog) +
      stepsSection(p, prog) +
      connectionSection(p) +
      '<section class="sheet"><h2>About this project</h2><dl class="facts">' +
      fact(
        "Project reference",
        "Identifies this project in operator commands and names its folder under .velte/projects/.",
        "<code>" +
          escapeHTML(p.ref) +
          "</code>" +
          copyButton(p.ref, "project reference"),
      ) +
      fact(
        "Created",
        "When the project was first requested.",
        created
          ? escapeHTML(
              dayFormat.format(created) + ", " + timeFormat.format(created),
            )
          : escapeHTML(p.created),
      ) +
      fact("Region", "Where the project runs.", escapeHTML(p.region)) +
      "</dl></section>" +
      activitySection(p),
    "narrow",
  );
  view.querySelector("#back").onclick = () => go("projects");
  const retry = view.querySelector("#retry");
  if (retry)
    retry.onclick = async () => {
      retry.disabled = true;
      try {
        await api("projects/" + encodeURIComponent(p.ref) + "/retry", "POST");
        await refresh();
      } catch (e) {
        notice(e.message);
        retry.disabled = false;
      }
    };
  const studio = view.querySelector("#studio");
  if (studio)
    studio.onclick = async () => {
      try {
        const creds = await api(
          "projects/" + encodeURIComponent(p.ref) + "/studio",
          "POST",
        );
        const target = view.querySelector("#access");
        if (!target) return;
        target.innerHTML =
          '<p class="about">Open Studio and enter this sign-in when the browser asks. Keep the password private: it gives full access to this project\'s data.</p><dl class="facts">' +
          fact(
            "Studio username",
            "The same for every project.",
            "<code>" +
              escapeHTML(creds.username) +
              "</code>" +
              copyButton(creds.username, "Studio username"),
          ) +
          '</dl><label>Studio password<span class="field"><input readonly>' +
          copyButton(creds.password, "Studio password") +
          '</span></label><div class="actions"><a class="link" target="_blank" rel="noreferrer">Open Studio</a></div>';
        target.querySelector("input").value = creds.password;
        const a = target.querySelector("a");
        a.href = creds.url;
        a.textContent = "Open Studio as " + creds.username;
        studio.hidden = true;
      } catch (e) {
        notice(e.message);
      }
    };
}
function missing() {
  frame(
    '<button class="breadcrumb" id="back">← Projects</button>' +
      title("This project is not available") +
      '<p class="lede">It may have been removed, or your account has not been granted access to it. An owner can grant access from a terminal with <code>python manage.py grant PROJECT_REF EMAIL</code>.</p>',
    "narrow",
  );
  view.querySelector("#back").onclick = () => go("projects");
}

/* ---------- Workspace settings ---------- */

function workspace() {
  const role = ROLES[member.role];
  frame(
    title("Workspace settings") +
      '<p class="lede">Who you are signed in as, and what your role lets you do.</p>' +
      '<section class="sheet"><h2>Your membership</h2><dl class="facts">' +
      fact(
        "Workspace",
        "The organization whose projects you can see.",
        escapeHTML(member.organization),
      ) +
      fact(
        "Signed in as",
        "Your console account. It is separate from any application account.",
        escapeHTML(member.email),
      ) +
      fact(
        "Role",
        "Decides what you can see and change.",
        escapeHTML(role?.label || member.role),
      ) +
      fact(
        "Region",
        "Every project runs on this computer.",
        escapeHTML(member.region),
      ) +
      "</dl></section>" +
      '<section class="sheet"><h2>What each role can do</h2><ul class="roles">' +
      Object.entries(ROLES)
        .map(
          ([id, r]) =>
            "<li" +
            (id === member.role ? ' class="mine"' : "") +
            "><h3>" +
            r.label +
            (id === member.role ? ' <span class="tag">Your role</span>' : "") +
            "</h3><p>" +
            r.can +
            "</p></li>",
        )
        .join("") +
      "</ul></section>" +
      '<section class="sheet"><h2>Adding people</h2><p class="about">Members are managed from a terminal on this computer, in the Velte folder. The terminal asks for a password of at least 12 characters.</p>' +
      "<h3>Add a member</h3>" +
      command("python manage.py add-user EMAIL --org ORG --role developer") +
      "<h3>Give a member access to one project</h3>" +
      command("python manage.py grant PROJECT_REF EMAIL") +
      '<p class="about">The project reference is shown on each project\'s page under “About this project”.</p></section>',
    "narrow",
  );
}

/* ---------- Guide ---------- */

const GUIDE = [
  {
    id: "start",
    title: "Start here",
    body: () =>
      "<p>Velte runs private Supabase projects on this computer. Each project is a complete backend of its own: a PostgreSQL database, user sign-in, file storage, realtime updates and server functions. Projects share nothing. Each one has separate keys, passwords, ports and data.</p>" +
      '<ol class="walk">' +
      "<li><h3>Create a project</h3><p>On the Projects page, choose New project and give it a name. Owners and developers can do this.</p></li>" +
      "<li><h3>Wait for Ready</h3><p>Velte builds the project in six steps and shows which one it is on. The first project takes the longest, because Docker downloads the Supabase services. Keep the Velte window open.</p></li>" +
      "<li><h3>Open the sample app</h3><p>On the project's page, choose Open sample app. Create a test account, add a job, upload a file and run the function. That exercises the same services your own application will use.</p></li>" +
      "<li><h3>Connect your own application</h3><p>Copy the Project URL and client key from the project's page into your code.</p></li>" +
      "</ol>" +
      '<p class="note">This is a pilot on a single computer and it is not backed up yet. Use made-up names, emails and files.</p>',
  },
  {
    id: "statuses",
    title: "What each status means",
    body: () =>
      '<dl class="terms">' +
      Object.keys(STATES)
        .map(
          (s) => "<dt>" + badge(s) + "</dt><dd>" + STATES[s].meaning + "</dd>",
        )
        .join("") +
      "</dl><p>Ready reports the most recent successful check. A project that later fails a check moves to Failed until it is retried.</p>",
  },
  {
    id: "provisioning",
    title: "What happens during provisioning",
    body: () =>
      "<p>Provisioning is how a request becomes a running project. Every project goes through the same steps in the same order, and a failure at any step leaves the project in Failed with the reason.</p>" +
      '<ol class="walk">' +
      STAGES.map(
        (s) =>
          "<li><h3>" +
          s.name +
          "</h3><p>" +
          s.about +
          "</p></li>",
      ).join("") +
      "</ol>" +
      "<p>When Velte is started with its two demonstration projects and both are Ready, it runs one more check across the pair and records “" +
      PAIR_OK +
      "” in both activity lists.</p>" +
      "<p>Retrying a failed project reuses its folder, keys and data. Nothing already stored is thrown away.</p>",
  },
  {
    id: "connect",
    title: "Connecting an application",
    body: () =>
      "<p>A Ready project shows three values on its page. Owners and developers of the project can read them.</p>" +
      '<dl class="terms">' +
      "<dt>Project URL</dt><dd>The address your application talks to, for example <code>http://127.0.0.1:24000</code>. Sign-in, data, files and functions all go through it.</dd>" +
      "<dt>Client key</dt><dd>Identifies your application to the project. It is meant to be used in browser and mobile code, because the access rules decide what each signed-in user can reach.</dd>" +
      "<dt>Session pool port</dt><dd>For direct PostgreSQL connections from this computer, such as psql, migrations or an ORM.</dd>" +
      "</dl>" +
      "<p>There are two kinds of account, and they never mix. A <b>workspace member</b> signs in to this console. An <b>application account</b> is a user of one project, created through that project's own sign-up, like the test account in the sample app.</p>" +
      "<p>Workspace owners can also request <b>Studio access</b> on a project's page. Studio is Supabase's dashboard for browsing tables, users and files, and each project has its own Studio sign-in.</p>",
  },
  {
    id: "roles",
    title: "Who can do what",
    body: () =>
      '<dl class="terms">' +
      Object.values(ROLES)
        .map((r) => "<dt>" + r.label + "</dt><dd>" + r.can + "</dd>")
        .join("") +
      "</dl><p>Members are added from a terminal on this computer, in the Velte folder:</p>" +
      command("python manage.py add-user EMAIL --org ORG --role developer") +
      "<p>To let a developer or viewer see a project they did not create:</p>" +
      command("python manage.py grant PROJECT_REF EMAIL"),
  },
  {
    id: "failed",
    title: "When a project fails",
    body: () =>
      "<p>Open the project. The coloured panel at the top names the step that stopped, gives the reason and suggests what to try. Then choose Retry provisioning.</p><p>The usual causes:</p>" +
      "<ul>" +
      "<li><b>Docker is not running.</b> Start Docker Desktop and wait for its engine, then retry.</li>" +
      "<li><b>No internet on the first start.</b> The first project needs to reach GitHub and the container registries.</li>" +
      "<li><b>A port is taken.</b> The first project uses ports 24000 to 24002, and each later project takes the next three. Free the port, then retry.</li>" +
      "<li><b>The SDK is not installed.</b> Run <code>npm ci --ignore-scripts</code> in the Velte folder.</li>" +
      "</ul>" +
      "<p>To look inside a project, open a terminal in its folder, <code>.velte/projects/PROJECT_REF/</code>, and list its services:</p>" +
      command("docker compose -f compose.yml ps") +
      "<p>To stop a project while keeping its data:</p>" +
      command("docker compose -f compose.yml stop") +
      "<p>Closing the Velte window stops the worker, so nothing new is built. Projects that are already running keep running in Docker.</p>",
  },
  {
    id: "storage",
    title: "Where everything is kept",
    body: () =>
      "<ul>" +
      "<li>Generated settings and private credentials live in the <code>.velte</code> folder next to Velte, under the current Windows user.</li>" +
      "<li>The console and every project listen on this computer only (127.0.0.1). Nothing is reachable from the network.</li>" +
      "<li>Each project keeps its database and files in its own Docker volumes.</li>" +
      "<li>To back up, copy the catalog and the <code>.velte</code> folder together. Tested backups and point-in-time recovery are planned for a later release.</li>" +
      "</ul>",
  },
  {
    id: "terms",
    title: "Words used in this console",
    body: () =>
      '<dl class="terms">' +
      "<dt>Project</dt><dd>One complete Supabase backend: database, sign-in, storage, realtime and functions.</dd>" +
      "<dt>Project reference</dt><dd>The 20-character ID that names a project in commands and on disk.</dd>" +
      "<dt>Worker</dt><dd>The part of Velte that builds projects. It runs inside the Velte window.</dd>" +
      "<dt>Gateway</dt><dd>The single address in front of a project's services. The Project URL points at it.</dd>" +
      "<dt>Client key</dt><dd>The key an application sends with every request so the project knows which app is calling.</dd>" +
      "<dt>Session pool</dt><dd>A shared set of database connections, for tools that speak PostgreSQL directly.</dd>" +
      "<dt>Access rules</dt><dd>Rules inside the database and storage that limit each signed-in user to their own rows and files. Supabase calls them row-level security policies.</dd>" +
      "<dt>Studio</dt><dd>Supabase's dashboard for one project.</dd>" +
      "<dt>Isolation check</dt><dd>A test that two projects cannot use each other's keys, users or files.</dd>" +
      "</dl>",
  },
];
function guide() {
  frame(
    title("Guide") +
      '<p class="lede">How this console works, in plain language. Every term used on the other pages is explained here.</p>' +
      '<div class="guide"><nav class="toc" aria-label="On this page"><h2>On this page</h2><ol>' +
      GUIDE.map(
        (s) => '<li><a href="#/guide/' + s.id + '">' + s.title + "</a></li>",
      ).join("") +
      '</ol></nav><div class="prose">' +
      GUIDE.map(
        (s) =>
          '<section id="guide-' +
          s.id +
          '"><h2>' +
          s.title +
          "</h2>" +
          s.body() +
          "</section>",
      ).join("") +
      "</div></div>",
  );
}

/* ---------- Loading and refreshing ---------- */

async function refresh(quiet = false) {
  const generation = ++revision;
  if (screen === "workspace" || screen === "guide") {
    painted = null;
    if (screen === "guide") guide();
    else workspace();
    return;
  }
  if (selected) {
    let p;
    try {
      p = await api("projects/" + encodeURIComponent(selected));
    } catch (e) {
      if (e.status !== 404 || generation !== revision) throw e;
      painted = null;
      return missing();
    }
    if (generation !== revision) return;
    const key = "detail:" + JSON.stringify(p);
    if (quiet && key === painted) return;
    painted = key;
    detail(p);
    return;
  }
  const rows = await api("projects");
  if (generation !== revision) return;
  const key = "list:" + JSON.stringify(rows);
  if (quiet && key === painted) return;
  painted = key;
  allProjects = rows;
  if (quiet && view.querySelector(".cards")) paintCards();
  else projectList();
}
async function start() {
  member = await api("session");
  showMember();
  readRoute();
  await refresh();
  settle(false);
}
document.querySelector("#cancel").onclick = () => dialog.close();
form.onsubmit = async (e) => {
  e.preventDefault();
  const button = form.querySelector("button:last-child");
  button.disabled = true;
  const name = form.elements.name.value.trim();
  if (submittedName !== null && submittedName !== name)
    requestKey = crypto.randomUUID();
  submittedName = name;
  try {
    const p = await api(
      "projects",
      "POST",
      { name },
      { "Idempotency-Key": requestKey },
    );
    dialog.close();
    go("projects/" + p.ref);
  } catch (err) {
    form.querySelector(".err").textContent = err.message;
  } finally {
    button.disabled = false;
  }
};
document.addEventListener("click", async (e) => {
  const button = e.target.closest?.("[data-copy]");
  if (!button) return;
  try {
    await navigator.clipboard.writeText(button.dataset.copy);
  } catch {
    return notice(
      "Copying is not available here. Select the text and copy it by hand.",
    );
  }
  const label = button.getAttribute("aria-label");
  button.textContent = "Copied";
  button.setAttribute("aria-label", "Copied");
  button.classList.add("copied");
  setTimeout(() => {
    button.textContent = "Copy";
    button.setAttribute("aria-label", label);
    button.classList.remove("copied");
  }, 1600);
});
// Poll quickly while a project is being built, slowly otherwise. A poll only
// repaints when something actually changed, so reading is never interrupted.
setInterval(() => {
  if (!member || dialog.open || document.hidden || screen !== "projects")
    return;
  const busy = view.querySelector(".badge.queued,.badge.provisioning");
  if (!busy && ++ticks % 6) return;
  refresh(true).then(
    () => (unreachable = false),
    (e) => {
      if (member && !unreachable) notice(e.message);
      unreachable = true;
    },
  );
}, 2500);
start().catch((err) => {
  if (!view.querySelector(".signin")) notice(err.message);
});
