// Runs after `next build`. Next.js writes small inline bootstrap scripts into
// every exported page. The Python server sends a strict Content-Security-Policy
// with no 'unsafe-inline', so it needs the SHA-256 of each of those scripts.
// This writes them to out/csp.json, which velte/web.py reads at startup.
import { createHash } from "node:crypto";
import { readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const out = join(import.meta.dirname, "..", "out");
const hashes = new Set();
const inline = /<script(?![^>]*\ssrc=)([^>]*)>([\s\S]*?)<\/script>/g;

for (const entry of readdirSync(out, { recursive: true, withFileTypes: true })) {
  if (!entry.isFile() || !entry.name.endsWith(".html")) continue;
  const html = readFileSync(join(entry.parentPath, entry.name), "utf8");
  for (const [, attributes, body] of html.matchAll(inline)) {
    // Data blocks such as application/json never execute and need no hash.
    const type = /\stype="([^"]*)"/.exec(attributes)?.[1] ?? "";
    if (type && !/^(module|text\/javascript)$/.test(type)) continue;
    if (!body) continue;
    hashes.add("sha256-" + createHash("sha256").update(body).digest("base64"));
  }
}

writeFileSync(join(out, "csp.json"), JSON.stringify([...hashes].sort()));
console.log(`Recorded ${hashes.size} inline script hashes in out/csp.json`);
