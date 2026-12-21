"use client";

import { useSyncExternalStore } from "react";
import { AppWindowIcon } from "@phosphor-icons/react";

/** Chrome and Edge's offer to install the page as an app. */
interface InstallOffer extends Event {
  prompt(): Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
}

// The browser makes its offer once, often before the page has drawn, so it
// is kept here from the moment this file loads.
let offer: InstallOffer | null = null;
const listeners = new Set<() => void>();
function changed(next: InstallOffer | null) {
  offer = next;
  for (const listener of listeners) listener();
}
if (typeof window !== "undefined") {
  window.addEventListener("beforeinstallprompt", (event) => {
    // Keep the offer for the button instead of the browser's own banner.
    event.preventDefault();
    changed(event as InstallOffer);
  });
  window.addEventListener("appinstalled", () => changed(null));
}

/**
 * Rendered by the root layout, so this file loads with the first page, the
 * sign-in page included, and is listening before the browser makes its offer.
 */
export function CatchInstallOffer() {
  return null;
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/**
 * Install Velte as an app with a window of its own. Shown only while the
 * browser offers it: not once installed, nor in a browser that cannot.
 */
export function InstallApp({ className }: { className?: string }) {
  const current = useSyncExternalStore(
    subscribe,
    () => offer,
    () => null,
  );
  if (!current) return null;
  return (
    <button
      type="button"
      aria-label="Install Velte as an app"
      title="Install Velte as an app"
      className={className}
      onClick={async () => {
        await current.prompt();
        const { outcome } = await current.userChoice;
        // An offer can be used once; the browser makes a new one if declined.
        if (outcome === "accepted" || offer === current) changed(null);
      }}
    >
      <AppWindowIcon aria-hidden size={17} />
    </button>
  );
}
