/* Velte: added to every page of a project's Studio by the project's gateway.
   Shows Velte's mark, links back to the list of projects, and sends
   documentation links to Velte's own guide instead of another website. */
(function () {
  var ICON =
    "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='7' fill='%233ecf8e'/%3E%3Cpath d='M9.5 9.5 16 23l6.5-13.5' fill='none' stroke='%230b1f16' stroke-width='3.4' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E";
  var REF = "VELTE_PROJECT_REF";

  /* Studio introduces itself in the browser's console by the upstream name.
     This script runs before Studio's own code, so its messages say Velte. */
  ["log", "info", "warn", "error", "debug"].forEach(function (kind) {
    var said = console[kind];
    if (typeof said !== "function") return;
    console[kind] = function () {
      var parts = Array.prototype.map.call(arguments, function (part) {
        return typeof part === "string" ? part.replace(/\bSupabase\b/g, "Velte") : part;
      });
      return said.apply(console, parts);
    };
  });

  /* Where the Velte console lives. It says so when it opens Studio. */
  var home = "";
  try {
    var saved = document.cookie.match(/(?:^|; )velte_home=([^;]+)/);
    home = saved ? decodeURIComponent(saved[1]) : "";
  } catch (error) {
    home = "";
  }
  /* Only a console on this computer: Studio is served to this computer only. */
  var local = home.match(/^http:\/\/(127\.0\.0\.1|localhost):\d{1,5}/);
  if (!local || local[0] !== home) {
    home = "http://" + location.hostname + ":7340";
  }
  var PROJECTS = home + "/";
  /* Velte's own overview of this project. Studio's home page is the older
     one, so every way to it leads here instead. */
  var OVERVIEW = home + "/project?ref=" + REF;
  var SETTINGS = OVERVIEW + "&view=settings";
  var LOGS = OVERVIEW + "&view=logs";
  /* The pages of Authentication that are Velte's own, by the name Studio
     gives its page for the same thing. Studio's pages for these ask a hosted
     service that is not here. */
  var AUTH = OVERVIEW + "&view=auth&page=";
  /* Storage's S3 page is Velte's own: Studio's asks Supabase's hosted
     service for its switch and keys. */
  var S3 = OVERVIEW + "&view=storage&page=s3";
  var AUTH_MOVED = {
    providers: "signin",
    sessions: "sessions",
    "rate-limits": "limits",
    mfa: "mfa",
    "url-configuration": "urls",
    hooks: "hooks",
    "oauth-apps": "apps",
    templates: "emails",
    "audit-logs": "audit",
    performance: "performance",
    protection: "protection",
    passkeys: "passkeys",
    "oauth-server": "oauth"
  };

  /* Two pages of a project are Velte's own: its overview and its general
     settings. Where Studio's page of the same name would open, this is the
     page to show instead. */
  function moved(path) {
    if (path === "/project/default" || path === "/project/default/") return OVERVIEW;
    /* Every settings page is Velte's own, so there is one settings screen,
       not two that look different. */
    var under = "/project/default/settings";
    if (path === under || path.indexOf(under + "/") === 0) {
      var page = path.slice(under.length + 1).split("/")[0];
      if (page === "api-keys") return OVERVIEW + "&view=keys";
      if (page === "jwt") return OVERVIEW + "&view=signing";
      return SETTINGS;
    }
    /* Logs are Velte's page too: it reads them from the services themselves. */
    if (path === "/project/default/logs" || path.indexOf("/project/default/logs/") === 0) {
      return LOGS;
    }
    if (path === "/project/default/storage/s3" || path.indexOf("/project/default/storage/s3/") === 0) {
      return S3;
    }
    var auth = "/project/default/auth/";
    if (path.indexOf(auth) === 0) {
      var asked = path.slice(auth.length).split("/")[0];
      if (AUTH_MOVED.hasOwnProperty(asked)) return AUTH + AUTH_MOVED[asked];
    }
    return "";
  }

  /* The menu beside Authentication. Studio lists two pages here, Users and
     Policies. Velte's own Authentication pages are added in the same three
     groups and the same order as Velte's menu, so it is one menu whichever
     side a page is on. */
  var AUTH_MANAGE = [["apps", "OAuth Apps"]];
  var AUTH_NOTIFY = [["emails", "Emails"]];
  var AUTH_CONFIGURE = [
    ["signin", "Sign In / Providers"],
    ["passkeys", "Passkeys"],
    ["oauth", "OAuth Server"],
    ["sessions", "Sessions"],
    ["limits", "Rate Limits"],
    ["mfa", "Multi-Factor"],
    ["urls", "URL Configuration"],
    ["protection", "Attack Protection"],
    ["hooks", "Auth Hooks"],
    ["audit", "Audit Logs"],
    ["performance", "Performance"]
  ];
  var AUTH_MADE = AUTH_MANAGE.length + AUTH_NOTIFY.length + AUTH_CONFIGURE.length + 1;

  function authItem(like, page, label) {
    var link = like.cloneNode(true);
    var name = link.querySelector("span");
    if (!name) return null;
    link.setAttribute("href", AUTH + page);
    link.setAttribute("data-velte-auth", page);
    link.removeAttribute("data-state");
    link.removeAttribute("aria-describedby");
    name.textContent = label;
    if (name.parentElement) name.parentElement.setAttribute("title", label);
    /* The arrow says a page is in another part of Studio. These are not. */
    var arrow = link.querySelector("svg");
    if (arrow && arrow.parentElement) arrow.parentElement.remove();
    return link;
  }

  function authItems(place, like, pages) {
    for (var i = 0; i < pages.length; i++) {
      var item = authItem(like, pages[i][0], pages[i][1]);
      if (item) place.appendChild(item);
    }
  }

  function authMenu() {
    var made = document.querySelectorAll("[data-velte-auth]");
    var nav =
      location.pathname.indexOf("/project/default/auth/") === 0
        ? document.querySelector('nav[aria-label="Sidebar"]')
        : null;
    var list = nav && nav.querySelector("ul");
    var users = nav && nav.querySelector('a[href="/project/default/auth/users"]');
    var policies = nav && nav.querySelector('a[href="/project/default/database/policies"]');
    var whole = users && policies && list && made.length === AUTH_MADE;
    for (var i = 0; whole && i < made.length; i++) whole = nav.contains(made[i]);
    if (whole) return;
    for (var j = 0; j < made.length; j++) made[j].remove();
    if (!users || !policies || !list) return;
    var group = users;
    while (group && group.parentElement !== list) group = group.parentElement;
    if (!group || !users.parentElement || !policies.parentElement) return;
    /* A group of its own for the emails, made like the first one. */
    var notify = group.cloneNode(true);
    var heading = notify.querySelector("span span");
    var first = notify.querySelector("a");
    var inside = first && first.parentElement;
    if (!heading || !inside) return;
    heading.textContent = "Notifications";
    while (inside.firstChild) inside.removeChild(inside.firstChild);
    notify.setAttribute("data-velte-auth", "notifications");
    authItems(inside, policies, AUTH_NOTIFY);
    authItems(users.parentElement, policies, AUTH_MANAGE);
    list.insertBefore(notify, group.nextSibling);
    authItems(policies.parentElement, policies, AUTH_CONFIGURE);
  }

  /* The menu beside Storage. Studio lists Files under Manage; Velte's S3
     page is added under Configuration, as Supabase's menu has it. */
  function storageMenu() {
    var made = document.querySelector("[data-velte-storage]");
    var nav =
      location.pathname.indexOf("/project/default/storage/") === 0
        ? document.querySelector('nav[aria-label="Sidebar"]')
        : null;
    var files = nav && nav.querySelector('a[href="/project/default/storage/files"]');
    var list = files && files.closest("ul");
    var group = files;
    while (group && group.parentElement && group.parentElement.parentElement !== list) group = group.parentElement;
    if (made && group && made.previousElementSibling === group) return;
    if (made) made.remove();
    if (!group || !group.parentElement) return;
    var config = group.cloneNode(true);
    var heading = config.querySelector("span span");
    var link = config.querySelector("a");
    var name = link && link.querySelector("p");
    var item = link && link.querySelector("li");
    if (!heading || !name || !item) return;
    heading.textContent = "Configuration";
    link.setAttribute("href", S3);
    link.removeAttribute("data-state");
    name.textContent = "S3";
    item.removeAttribute("aria-current");
    /* Not the page that is open: drop the marks of the current item. */
    var marks = ["font-semibold", "bg-sidebar-accent", "z-10"];
    var all = [item].concat(Array.prototype.slice.call(item.querySelectorAll("*")));
    for (var i = 0; i < all.length; i++) {
      for (var m = 0; m < marks.length; m++) all[i].classList.remove(marks[m]);
      if (all[i].classList.contains("text-foreground")) {
        all[i].classList.remove("text-foreground");
        all[i].classList.add("text-foreground-light");
      }
    }
    var extra = config.querySelectorAll("a");
    for (var k = 1; k < extra.length; k++) extra[k].parentElement.removeChild(extra[k]);
    config.setAttribute("data-velte-storage", "s3");
    group.parentElement.insertBefore(config, group.nextSibling);
  }

  /* The project menu. It lists the same pages, in the same order and with
     the same icons, as Velte's own menu, so the menu stays as it is when
     someone moves between one of these pages and one of Velte's. */
  var NAMED = {
    "Project Overview": "overview",
    "Table Editor": "editor",
    "SQL Editor": "sql",
    Database: "database",
    Authentication: "auth",
    Storage: "storage",
    "Edge Functions": "functions",
    Realtime: "realtime",
    Advisors: "advisors",
    Observability: "observability",
    Integrations: "integrations",
    "Project Settings": "settings"
  };

  /* The drawings of Velte's menu icons. */
  var DRAWN = {
    overview: '<path d="M219.31,108.68l-80-80a16,16,0,0,0-22.62,0l-80,80A15.87,15.87,0,0,0,32,120v96a8,8,0,0,0,8,8h64a8,8,0,0,0,8-8V160h32v56a8,8,0,0,0,8,8h64a8,8,0,0,0,8-8V120A15.87,15.87,0,0,0,219.31,108.68ZM208,208H160V152a8,8,0,0,0-8-8H104a8,8,0,0,0-8,8v56H48V120l80-80,80,80Z"/>',
    editor: '<path d="M224,48H32a8,8,0,0,0-8,8V192a16,16,0,0,0,16,16H216a16,16,0,0,0,16-16V56A8,8,0,0,0,224,48ZM40,112H80v32H40Zm56,0H216v32H96ZM216,64V96H40V64ZM40,160H80v32H40Zm176,32H96V160H216v32Z"/>',
    sql: '<path d="M128,128a8,8,0,0,1-3,6.25l-40,32a8,8,0,1,1-10-12.5L107.19,128,75,102.25a8,8,0,1,1,10-12.5l40,32A8,8,0,0,1,128,128Zm48,24H136a8,8,0,0,0,0,16h40a8,8,0,0,0,0-16Zm56-96V200a16,16,0,0,1-16,16H40a16,16,0,0,1-16-16V56A16,16,0,0,1,40,40H216A16,16,0,0,1,232,56ZM216,200V56H40V200H216Z"/>',
    database: '<path d="M128,24C74.17,24,32,48.6,32,80v96c0,31.4,42.17,56,96,56s96-24.6,96-56V80C224,48.6,181.83,24,128,24Zm80,104c0,9.62-7.88,19.43-21.61,26.92C170.93,163.35,150.19,168,128,168s-42.93-4.65-58.39-13.08C55.88,147.43,48,137.62,48,128V111.36c17.06,15,46.23,24.64,80,24.64s62.94-9.68,80-24.64ZM69.61,53.08C85.07,44.65,105.81,40,128,40s42.93,4.65,58.39,13.08C200.12,60.57,208,70.38,208,80s-7.88,19.43-21.61,26.92C170.93,115.35,150.19,120,128,120s-42.93-4.65-58.39-13.08C55.88,99.43,48,89.62,48,80S55.88,60.57,69.61,53.08ZM186.39,202.92C170.93,211.35,150.19,216,128,216s-42.93-4.65-58.39-13.08C55.88,195.43,48,185.62,48,176V159.36c17.06,15,46.23,24.64,80,24.64s62.94-9.68,80-24.64V176C208,185.62,200.12,195.43,186.39,202.92Z"/>',
    auth: '<path d="M128,112a28,28,0,0,0-8,54.83V184a8,8,0,0,0,16,0V166.83A28,28,0,0,0,128,112Zm0,40a12,12,0,1,1,12-12A12,12,0,0,1,128,152Zm80-72H176V56a48,48,0,0,0-96,0V80H48A16,16,0,0,0,32,96V208a16,16,0,0,0,16,16H208a16,16,0,0,0,16-16V96A16,16,0,0,0,208,80ZM96,56a32,32,0,0,1,64,0V80H96ZM208,208H48V96H208V208Z"/>',
    storage: '<path d="M216,72H130.67L102.93,51.2a16.12,16.12,0,0,0-9.6-3.2H40A16,16,0,0,0,24,64V200a16,16,0,0,0,16,16H216.89A15.13,15.13,0,0,0,232,200.89V88A16,16,0,0,0,216,72Zm0,128H40V64H93.33L123.2,86.4A8,8,0,0,0,128,88h88Z"/>',
    functions: '<path d="M215.79,118.17a8,8,0,0,0-5-5.66L153.18,90.9l14.66-73.33a8,8,0,0,0-13.69-7l-112,120a8,8,0,0,0,3,13l57.63,21.61L88.16,238.43a8,8,0,0,0,13.69,7l112-120A8,8,0,0,0,215.79,118.17ZM109.37,214l10.47-52.38a8,8,0,0,0-5-9.06L62,132.71l84.62-90.66L136.16,94.43a8,8,0,0,0,5,9.06l52.8,19.8Z"/>',
    realtime: '<path d="M128,88a40,40,0,1,0,40,40A40,40,0,0,0,128,88Zm0,64a24,24,0,1,1,24-24A24,24,0,0,1,128,152Zm73.71,7.14a80,80,0,0,1-14.08,22.2,8,8,0,0,1-11.92-10.67,63.95,63.95,0,0,0,0-85.33,8,8,0,1,1,11.92-10.67,80.08,80.08,0,0,1,14.08,84.47ZM69,103.09a64,64,0,0,0,11.26,67.58,8,8,0,0,1-11.92,10.67,79.93,79.93,0,0,1,0-106.67A8,8,0,1,1,80.29,85.34,63.77,63.77,0,0,0,69,103.09ZM248,128a119.58,119.58,0,0,1-34.29,84,8,8,0,1,1-11.42-11.2,103.9,103.9,0,0,0,0-145.56A8,8,0,1,1,213.71,44,119.58,119.58,0,0,1,248,128ZM53.71,200.78A8,8,0,1,1,42.29,212a119.87,119.87,0,0,1,0-168,8,8,0,1,1,11.42,11.2,103.9,103.9,0,0,0,0,145.56Z"/>',
    advisors: '<path d="M176,232a8,8,0,0,1-8,8H88a8,8,0,0,1,0-16h80A8,8,0,0,1,176,232Zm40-128a87.55,87.55,0,0,1-33.64,69.21A16.24,16.24,0,0,0,176,186v6a16,16,0,0,1-16,16H96a16,16,0,0,1-16-16v-6a16,16,0,0,0-6.23-12.66A87.59,87.59,0,0,1,40,104.49C39.74,56.83,78.26,17.14,125.88,16A88,88,0,0,1,216,104Zm-16,0a72,72,0,0,0-73.74-72c-39,.92-70.47,33.39-70.26,72.39a71.65,71.65,0,0,0,27.64,56.3A32,32,0,0,1,96,186v6h64v-6a32.15,32.15,0,0,1,12.47-25.35A71.65,71.65,0,0,0,200,104Zm-16.11-9.34a57.6,57.6,0,0,0-46.56-46.55,8,8,0,0,0-2.66,15.78c16.57,2.79,30.63,16.85,33.44,33.45A8,8,0,0,0,176,104a9,9,0,0,0,1.35-.11A8,8,0,0,0,183.89,94.66Z"/>',
    observability: '<path d="M237.2,151.87v0a47.1,47.1,0,0,0-2.35-5.45L193.26,51.8a7.82,7.82,0,0,0-1.66-2.44,32,32,0,0,0-45.26,0A8,8,0,0,0,144,55V80H112V55a8,8,0,0,0-2.34-5.66,32,32,0,0,0-45.26,0,7.82,7.82,0,0,0-1.66,2.44L21.15,146.4a47.1,47.1,0,0,0-2.35,5.45v0A48,48,0,1,0,112,168V96h32v72a48,48,0,1,0,93.2-16.13ZM76.71,59.75a16,16,0,0,1,19.29-1v73.51a47.9,47.9,0,0,0-46.79-9.92ZM64,200a32,32,0,1,1,32-32A32,32,0,0,1,64,200ZM160,58.74a16,16,0,0,1,19.29,1l27.5,62.58A47.9,47.9,0,0,0,160,132.25ZM192,200a32,32,0,1,1,32-32A32,32,0,0,1,192,200Z"/>',
    logs: '<path d="M88,64a8,8,0,0,1,8-8H216a8,8,0,0,1,0,16H96A8,8,0,0,1,88,64Zm128,56H96a8,8,0,0,0,0,16H216a8,8,0,0,0,0-16Zm0,64H96a8,8,0,0,0,0,16H216a8,8,0,0,0,0-16ZM56,56H40a8,8,0,0,0,0,16H56a8,8,0,0,0,0-16Zm0,64H40a8,8,0,0,0,0,16H56a8,8,0,0,0,0-16Zm0,64H40a8,8,0,0,0,0,16H56a8,8,0,0,0,0-16Z"/>',
    integrations: '<path d="M220.27,158.54a8,8,0,0,0-7.7-.46,20,20,0,1,1,0-36.16A8,8,0,0,0,224,114.69V72a16,16,0,0,0-16-16H171.78a35.36,35.36,0,0,0,.22-4,36.11,36.11,0,0,0-11.36-26.24,36,36,0,0,0-60.55,23.62,36.56,36.56,0,0,0,.14,6.62H64A16,16,0,0,0,48,72v32.22a35.36,35.36,0,0,0-4-.22,36.12,36.12,0,0,0-26.24,11.36,35.7,35.7,0,0,0-9.69,27,36.08,36.08,0,0,0,33.31,33.6,35.68,35.68,0,0,0,6.62-.14V208a16,16,0,0,0,16,16H208a16,16,0,0,0,16-16V165.31A8,8,0,0,0,220.27,158.54ZM208,208H64V165.31a8,8,0,0,0-11.43-7.23,20,20,0,1,1,0-36.16A8,8,0,0,0,64,114.69V72h46.69a8,8,0,0,0,7.23-11.43,20,20,0,1,1,36.16,0A8,8,0,0,0,161.31,72H208v32.23a35.68,35.68,0,0,0-6.62-.14A36,36,0,0,0,204,176a35.36,35.36,0,0,0,4-.22Z"/>',
    "import": '<path d="M224,144v64a8,8,0,0,1-8,8H40a8,8,0,0,1-8-8V144a8,8,0,0,1,16,0v56H208V144a8,8,0,0,1,16,0Zm-101.66,5.66a8,8,0,0,0,11.32,0l40-40a8,8,0,0,0-11.32-11.32L136,124.69V32a8,8,0,0,0-16,0v92.69L93.66,98.34a8,8,0,0,0-11.32,11.32Z"/>',
    keys: '<path d="M216.57,39.43A80,80,0,0,0,83.91,120.78L28.69,176A15.86,15.86,0,0,0,24,187.31V216a16,16,0,0,0,16,16H72a8,8,0,0,0,8-8V208H96a8,8,0,0,0,8-8V184h16a8,8,0,0,0,5.66-2.34l9.56-9.57A79.73,79.73,0,0,0,160,176h.1A80,80,0,0,0,216.57,39.43ZM224,98.1c-1.09,34.09-29.75,61.86-63.89,61.9H160a63.7,63.7,0,0,1-23.65-4.51,8,8,0,0,0-8.84,1.68L116.69,168H96a8,8,0,0,0-8,8v16H72a8,8,0,0,0-8,8v16H40V187.31l58.83-58.82a8,8,0,0,0,1.68-8.84A63.72,63.72,0,0,1,96,95.92c0-34.14,27.81-62.8,61.9-63.89A64,64,0,0,1,224,98.1ZM192,76a12,12,0,1,1-12-12A12,12,0,0,1,192,76Z"/>',
    settings: '<path d="M128,80a48,48,0,1,0,48,48A48.05,48.05,0,0,0,128,80Zm0,80a32,32,0,1,1,32-32A32,32,0,0,1,128,160Zm109.94-52.79a8,8,0,0,0-3.89-5.4l-29.83-17-.12-33.62a8,8,0,0,0-2.83-6.08,111.91,111.91,0,0,0-36.72-20.67,8,8,0,0,0-6.46.59L128,41.85,97.88,25a8,8,0,0,0-6.47-.6A112.1,112.1,0,0,0,54.73,45.15a8,8,0,0,0-2.83,6.07l-.15,33.65-29.83,17a8,8,0,0,0-3.89,5.4,106.47,106.47,0,0,0,0,41.56,8,8,0,0,0,3.89,5.4l29.83,17,.12,33.62a8,8,0,0,0,2.83,6.08,111.91,111.91,0,0,0,36.72,20.67,8,8,0,0,0,6.46-.59L128,214.15,158.12,231a7.91,7.91,0,0,0,3.9,1,8.09,8.09,0,0,0,2.57-.42,112.1,112.1,0,0,0,36.68-20.73,8,8,0,0,0,2.83-6.07l.15-33.65,29.83-17a8,8,0,0,0,3.89-5.4A106.47,106.47,0,0,0,237.94,107.21Zm-15,34.91-28.57,16.25a8,8,0,0,0-3,3c-.58,1-1.19,2.06-1.81,3.06a7.94,7.94,0,0,0-1.22,4.21l-.15,32.25a95.89,95.89,0,0,1-25.37,14.3L134,199.13a8,8,0,0,0-3.91-1h-.19c-1.21,0-2.43,0-3.64,0a8.08,8.08,0,0,0-4.1,1l-28.84,16.1A96,96,0,0,1,67.88,201l-.11-32.2a8,8,0,0,0-1.22-4.22c-.62-1-1.23-2-1.8-3.06a8.09,8.09,0,0,0-3-3.06l-28.6-16.29a90.49,90.49,0,0,1,0-28.26L61.67,97.63a8,8,0,0,0,3-3c.58-1,1.19-2.06,1.81-3.06a7.94,7.94,0,0,0,1.22-4.21l.15-32.25a95.89,95.89,0,0,1,25.37-14.3L122,56.87a8,8,0,0,0,4.1,1c1.21,0,2.43,0,3.64,0a8.08,8.08,0,0,0,4.1-1l28.84-16.1A96,96,0,0,1,188.12,55l.11,32.2a8,8,0,0,0,1.22,4.22c.62,1,1.23,2,1.8,3.06a8.09,8.09,0,0,0,3,3.06l28.6,16.29A90.49,90.49,0,0,1,222.9,142.12Z"/>'
  };

  /* A page of Velte's own that Studio's menu leaves out, listed where Velte's
     menu has it: beside the item named, after it or before it. */
  function added(key, label, address, beside, after) {
    var near = document.querySelector('a[data-sidebar="menu-button"][data-velte-item="' + beside + '"]');
    var place = near && near.closest("li");
    var made = document.querySelector('li[data-velte-added="' + key + '"]');
    if (!place) {
      if (made) made.remove();
      return;
    }
    if (made && (after ? made.previousElementSibling : made.nextElementSibling) === place) return;
    if (made) made.remove();
    var item = place.cloneNode(true);
    var link = item.querySelector("a");
    var name = item.querySelector("span");
    if (!link || !name) return;
    item.setAttribute("data-velte-added", key);
    link.setAttribute("href", address);
    link.setAttribute("data-active", "false");
    link.setAttribute("data-velte-item", key);
    link.setAttribute("title", label);
    link.removeAttribute("id");
    link.removeAttribute("aria-describedby");
    link.removeAttribute("aria-current");
    name.textContent = label;
    place.parentNode.insertBefore(item, after ? place.nextSibling : place);
  }

  function menu() {
    var links = document.querySelectorAll('a[data-sidebar="menu-button"]:not([data-velte-item])');
    for (var i = 0; i < links.length; i++) {
      var name = links[i].querySelector("span");
      var key = name && NAMED[(name.textContent || "").trim()];
      if (key) links[i].setAttribute("data-velte-item", key);
    }
    /* Studio's own logs page needs a logging service this installation does
       not run, so Studio leaves Logs out. Importing and the API keys are
       Velte's pages. */
    added("logs", "Logs", LOGS, "observability", true);
    added("keys", "API Keys", OVERVIEW + "&view=keys", "settings", false);
    added("import", "Import data", OVERVIEW + "&view=import", "keys", false);
  }

  /* Wide, with names beside the icons, or narrow: one choice for this menu
     and Velte's own. The two pages have different addresses and so share no
     storage, but both can read a cookie. Velte's menu starts narrow. */
  var BEHAVIOR = "supabase-sidebar-behavior";
  var behavior = "";

  function wide(kept) {
    return (kept || "").indexOf("open") >= 0;
  }

  try {
    var shared = document.cookie.match(/(?:^|; )velte_rail=(wide|compact)/);
    behavior = localStorage.getItem(BEHAVIOR) || "";
    if (shared ? (shared[1] === "wide") !== wide(behavior) : !behavior) {
      behavior = JSON.stringify(shared && shared[1] === "wide" ? "open" : "closed");
      localStorage.setItem(BEHAVIOR, behavior);
    }
  } catch (error) {}

  /* A choice made with the control at the foot of this menu is passed on. */
  function choice() {
    try {
      var kept = localStorage.getItem(BEHAVIOR) || "";
      if (kept === behavior) return;
      behavior = kept;
      document.cookie =
        "velte_rail=" + (wide(kept) ? "wide" : "compact") + "; Path=/; Max-Age=31536000; SameSite=Lax";
    } catch (error) {}
  }

  /* The part of Velte's guide that covers each area of the documentation. */
  var TOPICS = [
    ["/docs/guides/database/extensions/wrappers", "integrations"],
    ["/docs/guides/database/vault", "integrations"],
    ["/docs/guides/database/webhooks", "integrations"],
    ["/docs/guides/cron", "integrations"],
    ["/docs/guides/queues", "integrations"],
    ["/docs/guides/graphql", "integrations"],
    ["/docs/guides/database/extensions", "extensions"],
    ["/docs/guides/database/database-linter", "access"],
    ["/docs/guides/database/postgres/row-level-security", "access"],
    ["/docs/guides/database", "tables"],
    ["/docs/learn/auth-deep-dive", "access"],
    ["/docs/guides/auth/row-level-security", "access"],
    ["/docs/guides/auth", "sign-in"],
    ["/docs/guides/storage", "files"],
    ["/docs/guides/functions", "functions"],
    ["/docs/guides/realtime", "realtime"],
    ["/docs/guides/api", "connect"],
    ["/docs/guides/self-hosting", "services"],
    ["/docs/guides/troubleshooting", "failed"],
    ["/docs/reference", "connect"],
    ["/supabase/supabase/tree/master/examples/edge-functions", "functions"],
    ["/supabase/splinter", "access"],
    ["/supabase/pg_graphql", "extensions"],
    ["/supabase/pg_net", "extensions"],
    ["/supabase/index_advisor", "extensions"],
    ["/supabase/wrappers", "extensions"]
  ];

  function outside(url) {
    var host = url.hostname;
    if (host === "supabase.com" || host.slice(-13) === ".supabase.com") return true;
    return host === "github.com" && /^\/(orgs\/)?supabase(\/|-|_)/.test(url.pathname + "/");
  }

  function ours(url) {
    if (url.hostname === "status.supabase.com") {
      return home + "/project?ref=" + REF + "#services";
    }
    for (var i = 0; i < TOPICS.length; i++) {
      if (url.pathname.indexOf(TOPICS[i][0]) === 0) {
        return home + "/guide#" + TOPICS[i][1];
      }
    }
    return home + "/guide";
  }

  /* Studio's pages about organizations belong to the hosted service and fail
     here. The list of projects is Velte's. */
  function elsewhere(path) {
    return (
      path === "/organizations" ||
      path === "/org" ||
      path.indexOf("/org/") === 0 ||
      path === "/new" ||
      path.indexOf("/new/") === 0 ||
      path.indexOf("/support") === 0 ||
      path.indexOf("/project/undefined") === 0 ||
      path.indexOf("/project/null") === 0
    );
  }

  /* Connectors to outside services (Airtable, Stripe, BigQuery and the like).
     Each needs an account and a key at that service, so none can be checked
     here. They are left out of Integrations, and their pages lead back to it. */
  function connector(path, query) {
    if (query.indexOf("category=wrapper") >= 0) return true;
    return path.indexOf("/integrations/") >= 0 && path.indexOf("_wrapper") >= 0;
  }

  function fix(link) {
    var url;
    try {
      url = new URL(link.href);
    } catch (error) {
      return;
    }
    if (url.origin === location.origin && elsewhere(url.pathname)) {
      link.setAttribute("href", PROJECTS);
      link.setAttribute("data-velte-home", "");
      return;
    }
    if (url.origin === location.origin && moved(url.pathname)) {
      link.setAttribute("href", moved(url.pathname));
      link.setAttribute("data-velte-overview", "");
      return;
    }
    if (!outside(url)) return;
    link.setAttribute("href", ours(url));
    link.setAttribute("target", "velte-guide");
    link.removeAttribute("rel");
  }

  function linkOf(event) {
    var target = event.target;
    return target && target.closest ? target.closest("a[href]") : null;
  }

  ["pointerover", "focusin", "mousedown", "auxclick", "contextmenu"].forEach(
    function (kind) {
      document.addEventListener(
        kind,
        function (event) {
          var link = linkOf(event);
          if (link) fix(link);
        },
        true
      );
    }
  );

  document.addEventListener(
    "click",
    function (event) {
      var target = event.target;
      /* Help opens Velte's guide. Studio's own help panel offers an assistant,
         a status page and a community that belong to the hosted service. */
      if (target && target.closest && target.closest("#help-dropdown-button")) {
        event.preventDefault();
        event.stopImmediatePropagation();
        open.call(window, home + "/guide", "velte-guide");
        return;
      }
      var link = linkOf(event);
      if (!link) return;
      fix(link);
      var back = link.hasAttribute("data-velte-home");
      if (!back && !link.hasAttribute("data-velte-overview")) return;
      if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      /* Studio would otherwise handle this link itself and stay where it is. */
      event.preventDefault();
      event.stopImmediatePropagation();
      location.assign(back ? PROJECTS : link.getAttribute("href"));
    },
    true
  );

  var open = window.open;
  window.open = function (address) {
    try {
      var url = new URL(String(address), location.href);
      if (outside(url)) return open.call(window, ours(url), "velte-guide");
    } catch (error) {}
    return open.apply(window, arguments);
  };

  var style = document.createElement("style");
  style.textContent =
    "a[data-velte-home]{gap:8px;padding:3px 8px 3px 3px;border-radius:6px;color:inherit;text-decoration:none;white-space:nowrap;transition:background-color .15s ease-out}" +
    "a[data-velte-home]:hover{background:rgba(127,127,127,.16)}" +
    "a[data-velte-home]:focus-visible{outline:2px solid #3ecf8e;outline-offset:1px}" +
    "a[data-velte-home] img{height:22px;width:22px}" +
    "a[data-velte-home] span{position:static;width:auto;height:auto;margin:0;padding:0;overflow:visible;clip:auto;clip-path:none;white-space:nowrap;font-size:13px;line-height:1}" +
    "a[data-velte-home]+div::before{content:'/';font-size:17px;font-weight:300;line-height:1;opacity:.3}" +
    /* Parts of Studio that need a service Velte does not run: the AI
       assistant (no key is set up) and the Stripe sync (deploys through the
       hosted service). Shown, they would only fail. */
    "#assistant-trigger,[data-velte-off],a[href*='/integrations/stripe_sync_engine']{display:none!important}" +
    "a[data-velte-bell]{position:relative;flex:none;color:inherit;text-decoration:none}" +
    "img[data-velte-count]{position:absolute;top:-6px;right:-6px;width:18px;height:18px;max-width:none;pointer-events:none}" +
    "img[data-velte-count][hidden]{display:none}" +
    /* Connectors to outside services, which cannot be checked here. */
    "a[href*='/integrations/'][href*='_wrapper'],a[href*='category=wrapper']{display:none!important}" +
    /* Velte's icons in the project menu, drawn in the colour of the words.
       Velte's own menu carries no mark on Advisors, so there is none here. */
    "a[data-velte-item]>svg,a[data-velte-item]>div.absolute.rounded-full{display:none!important}" +
    "a[data-velte-item]>span{line-height:1.2}" +
    "a[data-velte-item]::before{content:'';flex:none;width:20px;height:20px;background:currentColor;" +
    "-webkit-mask:var(--velte-icon) center/contain no-repeat;mask:var(--velte-icon) center/contain no-repeat}";
  for (var drawing in DRAWN) {
    style.textContent +=
      'a[data-velte-item="' + drawing + '"]{--velte-icon:url("data:image/svg+xml,' +
      encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">' + DRAWN[drawing] + "</svg>") +
      '")}';
  }
  document.head.appendChild(style);

  /* The bell, beside the other round buttons as on Velte's own pages. The
     list is Velte's, so the bell opens it there. The count is a picture the
     console draws for whoever is signed in to it: this page, which is at
     another address, can show it and cannot read it. */
  var NOTICES = OVERVIEW + "&notifications=open";
  var COUNT = home + "/api/notifications/badge.svg";

  function count() {
    var shown = document.querySelector("img[data-velte-count]");
    if (shown && document.visibilityState === "visible") {
      shown.setAttribute("src", COUNT + "?at=" + Date.now());
    }
  }

  function bell() {
    var help = document.getElementById("help-dropdown-button");
    var row = help && help.parentElement;
    if (!row || row.querySelector("a[data-velte-bell]")) return;
    var link = document.createElement("a");
    link.className = help.className;
    link.setAttribute("data-velte-bell", "");
    link.setAttribute("href", NOTICES);
    link.setAttribute("aria-label", "Notifications");
    link.setAttribute("title", "Notifications");
    link.innerHTML =
      '<svg xmlns="http://www.w3.org/2000/svg" width="17" height="17" viewBox="0 0 256 256" fill="currentColor" aria-hidden="true"><path d="M221.8,175.94C216.25,166.38,208,139.33,208,104a80,80,0,1,0-160,0c0,35.34-8.26,62.38-13.81,71.94A16,16,0,0,0,48,200H88.81a40,40,0,0,0,78.38,0H208a16,16,0,0,0,13.8-24.06ZM128,216a24,24,0,0,1-22.62-16h45.24A24,24,0,0,1,128,216ZM48,184c7.7-13.24,16-43.92,16-80a64,64,0,1,1,128,0c0,36.05,8.28,66.73,16,80Z"/></svg>';
    var shown = document.createElement("img");
    shown.setAttribute("alt", "");
    shown.setAttribute("data-velte-count", "");
    shown.hidden = true;
    shown.addEventListener("load", function () {
      shown.hidden = false;
    });
    shown.addEventListener("error", function () {
      shown.hidden = true;
    });
    link.appendChild(shown);
    row.appendChild(link);
    count();
  }

  setInterval(count, 30000);
  document.addEventListener("visibilitychange", count);

  function brand() {
    var icons = document.querySelectorAll('link[rel~="icon"], link[rel^="apple-touch-icon"]');
    for (var i = 0; i < icons.length; i++) {
      if (icons[i].getAttribute("href") !== ICON) {
        icons[i].setAttribute("href", ICON);
        icons[i].setAttribute("type", "image/svg+xml");
        icons[i].removeAttribute("sizes");
      }
    }
    var logos = document.querySelectorAll('img[alt="Supabase"], img[src*="supabase-logo"]');
    for (var j = 0; j < logos.length; j++) {
      var logo = logos[j];
      logo.setAttribute("src", ICON);
      logo.setAttribute("alt", "Velte");
      var link = logo.closest("a");
      if (link) {
        link.setAttribute("data-velte-home", "");
        link.setAttribute("href", PROJECTS);
        var label = link.querySelector("span");
        if (label) label.textContent = "All projects";
      }
    }
    menu();
    authMenu();
    storageMenu();
    choice();
    bell();
    var buttons = document.querySelectorAll("button:not([data-velte-seen])");
    for (var k = 0; k < buttons.length; k++) {
      var words = buttons[k].textContent || "";
      buttons[k].setAttribute("data-velte-seen", "");
      if (words.length < 40 && words.indexOf("Assistant") >= 0) {
        buttons[k].setAttribute("data-velte-off", "");
      }
    }
    if (elsewhere(location.pathname)) {
      location.replace(PROJECTS);
      return;
    }
    if (moved(location.pathname)) {
      location.replace(moved(location.pathname));
      return;
    }
    if (connecting(location.search)) {
      location.replace(connecting(location.search));
      return;
    }
    if (connector(location.pathname, location.search)) {
      location.replace("/project/default/integrations");
      return;
    }
    var title = document.title;
    if (title === "Supabase") {
      document.title = "Velte";
    } else if (title.slice(-11) === " | Supabase") {
      document.title = title.slice(0, -11);
    }
  }

  /* Connecting an application is Velte's own screen, with Velte's wording
     and this project's real addresses. Studio asks for its panel in the
     page's address, so that is where the request is caught. The part it
     asked for opens there. */
  var PARTS = { framework: "app", server: "app", direct: "database", orm: "database", mcp: "agent" };

  function connecting(search) {
    var asked = "&" + search.slice(1) + "&";
    if (asked.indexOf("&showConnect=true&") < 0) return "";
    var tab = asked.match(/&connectTab=([a-z]+)&/);
    return OVERVIEW + "&connect=" + ((tab && PARTS[tab[1]]) || "app");
  }

  /* The wording of the page. The product shown here is Velte, so its name
     replaces the upstream one in what people read. Code is left alone: the
     packages and settings an application uses keep their real names. */
  var CODE = "script,style,textarea,pre,code,kbd,.monaco-editor,[contenteditable=true]";
  var settled = false;

  /* The values every Edge Function is given. Velte gives a function each of
     them under its own name as well (VELTE_URL beside the upstream name), so
     on the functions pages that is the name shown. Editors and code samples
     are left alone: what is written there keeps working. */
  var GIVEN = /\bSUPABASE_(URL|DB_URL|PUBLISHABLE_KEYS|SECRET_KEYS|ANON_KEY|SERVICE_ROLE_KEY|JWKS)\b/g;
  var WRITTEN = "script,style,textarea,pre,.monaco-editor,[contenteditable=true]";

  function ours(whole, name) {
    return "VELTE_" + name;
  }

  /* Example code for an application, on the Data API's own pages. Velte's
     client package is what an application installs, so the examples name it
     and call the client "velte", as Velte's guide does. Copying an example
     gives the same text as is shown. */
  var CLIENT = /supabase(Url|Key|Client)?(?![\w-])/g;

  function examples() {
    var path = location.pathname;
    return path.indexOf("/integrations/data_api") >= 0 || /\/project\/[^\/]+\/api(\/|\b)/.test(path + "/");
  }

  function clientWord(whole, tail, at, all) {
    var before = at ? all.charAt(at - 1) : "";
    var after = all.substr(at + whole.length, 4);
    if (/[\w@\/.-]/.test(before) || after.charAt(0) === "/" || after.indexOf(".co") === 0) return whole;
    return "velte" + (tail || "");
  }

  function example(text) {
    return text
      .replace(/@supabase\/supabase-js/g, "velte-client")
      .replace(/\bSUPABASE_/g, "VELTE_")
      .replace(CLIENT, clientWord);
  }

  try {
    var board = navigator.clipboard;
    var write = board && board.writeText;
    if (write) {
      board.writeText = function (text) {
        var copied = typeof text === "string" && examples() && /supabase/i.test(text) ? example(text) : text;
        return write.call(board, copied);
      };
    }
    var writeAll = board && board.write;
    if (writeAll && window.ClipboardItem) {
      /* Studio's copy buttons hand over an item, not plain text. The item is
         remade at once, with its text still to come, so the browser treats it
         as part of the same click. */
      board.write = function (items) {
        if (!examples() || !items || !items.length) return writeAll.call(board, items);
        var remade = Array.prototype.map.call(items, function (item) {
          if (!item || !item.types || item.types.indexOf("text/plain") < 0) return item;
          var parts = {};
          item.types.forEach(function (kind) {
            parts[kind] =
              kind === "text/plain"
                ? item
                    .getType(kind)
                    .then(function (blob) {
                      return blob.text();
                    })
                    .then(function (text) {
                      return new Blob([/supabase/i.test(text) ? example(text) : text], { type: kind });
                    })
                : item.getType(kind);
          });
          return new ClipboardItem(parts);
        });
        return writeAll.call(board, remade);
      };
    }
  } catch (error) {}

  /* Studio's own copy buttons copy by selecting the text out of sight. */
  document.addEventListener(
    "copy",
    function (event) {
      if (!examples() || !event.clipboardData) return;
      var picked = String(document.getSelection ? document.getSelection() : "");
      if (!/supabase/i.test(picked)) return;
      event.clipboardData.setData("text/plain", example(picked));
      event.preventDefault();
    },
    true
  );

  /* A file the tools offer to download is named for Velte. */
  document.addEventListener(
    "click",
    function (event) {
      var file = event.target && event.target.closest ? event.target.closest("a[download]") : null;
      var name = file ? file.getAttribute("download") : "";
      if (name && /supabase/i.test(name)) file.setAttribute("download", name.replace(/supabase/gi, "velte"));
    },
    true
  );

  /* The upstream command-line tool. Velte has none, so a panel that only
     tells people to run it is taken out, not renamed. */
  var TOOL = /^supabase (link|start|stop|init|login|db|migration|gen|functions|secrets|status)\b/;

  function sampleOf(el) {
    return el.closest("pre,.monaco-editor,textarea");
  }

  function panel(el) {
    return el.closest("div.rounded-lg.border");
  }

  /* Sentences that are only true of the upstream service, and what is true
     here. Looked up by the upstream wording. */
  var SAID = {
    "Run your first migration": "No migrations yet",
    "Create and run your first migration using the Supabase CLI.":
      "None are recorded for this project. Change its tables in the Table Editor or the SQL Editor."
  };
  /* The same, for sentences recognised by how they begin. */
  var BEGINS = [
    [
      "Data API settings are configured via config.toml",
      "Data API settings are kept in this project's .env file, under .velte/projects on the computer running Velte."
    ],
    [
      "When running Supabase locally with the CLI",
      "For this to work, PGRST_DB_SCHEMAS in this project's .env file must also list the "
    ]
  ];

  function reword(node) {
    var text = node.nodeValue;
    if (!text || text.length < 4) return;
    var parent = node.parentElement;
    if (!parent) return;
    var next = text;
    var alone = text.trim();
    var upstream = alone.replace(/\bVelte\b/g, "Supabase");
    if (SAID[alone] || SAID[alone.replace(/\bVelte\b/g, "Supabase")]) {
      node.nodeValue = SAID[alone] || SAID[alone.replace(/\bVelte\b/g, "Supabase")];
      return;
    }
    for (var b = 0; b < BEGINS.length; b++) {
      if (upstream.indexOf(BEGINS[b][0]) === 0) {
        node.nodeValue = BEGINS[b][1];
        return;
      }
    }
    if (upstream.indexOf("The Supabase CLI comes with") === 0) {
      /* A note about the upstream tool beside a report. */
      var note = parent.closest("div.text-xs");
      if (note && note.parentElement) {
        note.parentElement.setAttribute("data-velte-off", "");
        return;
      }
    }
    if (alone === "docker-compose.yml" && !sampleOf(parent)) {
      /* The file a Velte project keeps its services in. */
      node.nodeValue = text.replace("docker-compose.yml", "compose.yml");
      return;
    }
    if (alone === "supabase/config.toml" || TOOL.test(alone) || (alone === "supabase" && parent.closest(".font-mono"))) {
      var box = panel(parent);
      if (box) {
        box.setAttribute("data-velte-off", "");
        return;
      }
    }
    if ((alone.match(/^supabase\/[\w.-]+/) || [""])[0] === alone && parent.closest("a")) {
      /* An extension's source, named by its repository: the extension's own
         name is enough. */
      node.nodeValue = text.replace("supabase/", "");
      return;
    }
    var sample = parent.closest("pre");
    if (sample && !parent.closest(".monaco-editor") && /(^|\s)(npx )?supabase (gen|link|start|init|login|db|migration|functions|secrets)\b/.test(sample.textContent)) {
      /* A command for the upstream tool, shown as an example, with the
         heading above it when it has one. */
      var shown = sample.closest(".codeBlockWrapper") || sample;
      var step = shown;
      for (var up = 0; up < 2 && step.parentElement; up++) {
        step = step.parentElement;
        if (step.firstElementChild && /^H[1-6]/.test(step.firstElementChild.tagName)) {
          shown = step;
          break;
        }
      }
      shown.setAttribute("data-velte-off", "");
      return;
    }
    if (upstream.indexOf("You can generate types from your database either through the") === 0) {
      /* "...either through the [upstream tool], or by downloading..." */
      var tool = node.nextSibling;
      while (tool && tool.nodeType === 3 && !tool.nodeValue.trim()) tool = tool.nextSibling;
      var rest = tool && tool.nextSibling;
      if (tool && tool.nodeType === 1 && rest && rest.nodeType === 3) {
        node.nodeValue = "You can generate types from your database by ";
        tool.setAttribute("data-velte-off", "");
        rest.nodeValue = rest.nodeValue.replace(/^,? ?or by /, "");
        return;
      }
    }
    if (/supabase/i.test(next) && examples() && (sample || parent.closest("code")) && !parent.closest(".monaco-editor")) {
      next = example(next);
    }
    if (next.indexOf("upabase") >= 0 && !parent.closest(CODE)) {
      var whole = next.trim();
      var label = parent.previousElementSibling;
      if (
        (whole === "Supabase" || whole === "supabase.com") &&
        label &&
        parent.parentElement &&
        /^(built by|website)/i.test((label.textContent || "").trim())
      ) {
        /* "Built by" and "Website" credits for the upstream company. */
        parent.parentElement.setAttribute("data-velte-off", "");
        return;
      }
      next = next.replace(/\bSupabase\b/g, "Velte");
    }
    if (
      next.indexOf("SUPABASE_") >= 0 &&
      location.pathname.indexOf("/functions") >= 0 &&
      !parent.closest(WRITTEN)
    ) {
      next = next.replace(GIVEN, ours);
    }
    if (next !== text) node.nodeValue = next;
  }

  function sweep(root) {
    if (!root) return;
    if (root.nodeType === 3) {
      reword(root);
      return;
    }
    if (root.nodeType !== 1) return;
    var walker = document.createTreeWalker(root, 4);
    var node = walker.nextNode();
    while (node) {
      reword(node);
      node = walker.nextNode();
    }
    var named = root.querySelectorAll('[placeholder*="Supabase"],[title*="Supabase"],[aria-label*="Supabase"]');
    for (var i = 0; i < named.length; i++) {
      var kinds = ["placeholder", "title", "aria-label"];
      for (var k = 0; k < kinds.length; k++) {
        var value = named[i].getAttribute(kinds[k]);
        if (value && value.indexOf("Supabase") >= 0) {
          named[i].setAttribute(kinds[k], value.replace(/\bSupabase\b/g, "Velte"));
        }
      }
    }
  }

  brand();
  new MutationObserver(function (records) {
    brand();
    if (!settled) return;
    for (var i = 0; i < records.length; i++) {
      var record = records[i];
      if (record.type === "characterData") {
        reword(record.target);
      } else {
        for (var j = 0; j < record.addedNodes.length; j++) sweep(record.addedNodes[j]);
      }
    }
  }).observe(document.documentElement, {
    childList: true,
    subtree: true,
    characterData: true
  });

  /* Wording waits until the page has started, so Studio finds its own first
     page as it left it. */
  function settle() {
    if (settled) return;
    settled = true;
    sweep(document.body);
  }
  if (document.readyState === "complete") {
    setTimeout(settle, 0);
  } else {
    window.addEventListener("load", function () {
      setTimeout(settle, 0);
    });
    setTimeout(settle, 4000);
  }
})();
