// The client for a Velte project. A Velte project speaks the same protocol as
// the open-source client this is built from, which is bundled in, so nothing
// else needs installing. See LICENSE for that client's notice.
import { createClient as create } from "@supabase/supabase-js";

export * from "@supabase/supabase-js";
// The client's own type, under this package's name.
export { SupabaseClient as VelteClient } from "@supabase/supabase-js";

export const VERSION = "1.0.0";

/**
 * Connect to a Velte project.
 * @param {string} url The Project URL from Connect.
 * @param {string} key The publishable key from Connect.
 * @param {object} [options]
 */
export function createClient(url, key, options = {}) {
  if (!url || !key) {
    throw new Error(
      "createClient needs the Project URL and a key. Both are on the project's Connect screen.",
    );
  }
  const global = options.global ?? {};
  // Live changes are joined as the signed-in person, or with no token at
  // all: the project then lets the connection in as the key it came with.
  // (The key itself is not a token the live-changes service can read.)
  const whoever = async () => {
    if (options.accessToken) return await options.accessToken();
    const { data } = await client.auth.getSession();
    return data.session?.access_token ?? null;
  };
  const client = create(url, key, {
    ...options,
    global: {
      ...global,
      headers: { "X-Client-Info": "velte-client-js/" + VERSION, ...global.headers },
    },
    realtime: { accessToken: whoever, ...options.realtime },
  });
  // Closing the live-changes connection takes a moment, and a join made in
  // that moment was left waiting until it timed out (a page that leaves a
  // channel and joins one straight away does this). Open the new connection
  // as soon as the old one has closed instead.
  const live = client.realtime;
  const connect = live.connect.bind(live);
  live.connect = () => {
    if (!live.isDisconnecting()) return connect();
    const waiting = setInterval(() => {
      if (live.isDisconnecting()) return;
      clearInterval(waiting);
      connect();
    }, 10);
  };
  return client;
}
