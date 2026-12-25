/* Included in the Studio branding closure by the authenticated public proxy.
   Keep the existing gateway script working until each project next starts. */
function velteReturn(href) {
  if (window.parent === window) location.replace(href);
  else window.parent.postMessage({ type: "velte:navigate", href: href }, home);
}

function velteShare(kept) {
  if (window.parent === window) return false;
  var mode = { open: "wide", closed: "compact", expandable: "hover" }[JSON.parse(kept)];
  if (mode) {
    document.cookie = "velte_rail=" + mode + "; Path=/; Max-Age=31536000; SameSite=Lax; Secure";
    window.parent.postMessage({ type: "velte:rail", mode: mode }, home);
  }
  return true;
}

if (window.parent !== window) {
  /* Older gateways only distinguished wide from narrow. Seed all three
     values before Studio reads its native preference. */
  try {
    var pref = document.cookie.match(/(?:^|; )velte_rail=(wide|compact|hover)/);
    if (pref) {
      var value = { wide: "open", compact: "closed", hover: "expandable" }[pref[1]];
      localStorage.setItem(BEHAVIOR, JSON.stringify(value));
    }
  } catch (error) {}

  window.addEventListener("click", function (event) {
    if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    var link = linkOf(event);
    if (!link) {
      setTimeout(choice, 100);
      return;
    }
    fix(link);
    if (link.origin !== home || (link.pathname !== "/" && link.pathname !== "/project")) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    velteReturn(link.href);
  }, true);
  document.addEventListener("DOMContentLoaded", function () {
    window.parent.postMessage({ type: "velte:ready" }, home);
  });
}
