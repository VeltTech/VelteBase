/** One preference for the project picker, console and isolated database tools. */
export type RailMode = "wide" | "compact" | "hover";

const RAIL = "velte-rail";
let memory: RailMode = "hover";

export function isRailMode(value: unknown): value is RailMode {
  return value === "wide" || value === "compact" || value === "hover";
}

export function railMode(): RailMode {
  try {
    const cookie = document.cookie.match(/(?:^|; )velte_rail=(wide|compact|hover)(?:;|$)/);
    if (isRailMode(cookie?.[1])) return cookie[1];
    const previous = window.localStorage.getItem(RAIL);
    if (isRailMode(previous)) return previous;
  } catch {
    // Keep the session preference when browser storage is disabled.
  }
  return memory;
}

export function setRailMode(mode: RailMode) {
  memory = mode;
  try {
    // Local Studio on a different port shares this non-sensitive cookie.
    document.cookie = "velte_rail=" + mode + "; Path=/; Max-Age=31536000; SameSite=Lax";
    window.localStorage.setItem(RAIL, mode);
  } catch {
    // Restricted browsing can still use the control.
  }
  window.dispatchEvent(new Event(RAIL));
}

export function watchRail(notify: () => void) {
  window.addEventListener("storage", notify);
  window.addEventListener("pageshow", notify);
  window.addEventListener("focus", notify);
  window.addEventListener(RAIL, notify);
  return () => {
    window.removeEventListener("storage", notify);
    window.removeEventListener("pageshow", notify);
    window.removeEventListener("focus", notify);
    window.removeEventListener(RAIL, notify);
  };
}
