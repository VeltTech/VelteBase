// Compare source fingerprints so the launcher rebuilds only a stale export.
import { createHash } from "node:crypto";
import { existsSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const root = join(import.meta.dirname, "..");
// The VPS checks a staged export before replacing the live pages.
const output = process.argv[2] === "--check-dir" ? process.argv[3] : join(root, "out");
const stamp = join(output, "build-id.txt");
const files = ["package.json", "package-lock.json", "tsconfig.json"];
for (const name of readdirSync(root)) {
  if (/^(next|postcss|tailwind)\.config\./.test(name)) files.push(name);
}
for (const folder of ["src", "public", "scripts"]) {
  if (!existsSync(join(root, folder))) continue;
  for (const name of readdirSync(join(root, folder), {
    recursive: true,
    withFileTypes: true,
  })) {
    if (name.isFile())
      files.push(
        join(name.parentPath, name.name)
          .slice(root.length + 1)
          .replaceAll("\\", "/"),
      );
  }
}
const hash = createHash("sha256");
for (const file of files.sort())
  hash
    .update(file)
    .update("\0")
    .update(readFileSync(join(root, file)));
const id = hash.digest("hex");
if (process.argv.includes("--record")) {
  writeFileSync(stamp, id);
} else if (
  !existsSync(stamp) ||
  readFileSync(stamp, "utf8") !== id ||
  [
    "index.html",
    "csp.json",
    "project.html",
    "studio.html",
    "settings.html",
    "_next/static",
  ].some((name) => !existsSync(join(output, name)))
) {
  process.exitCode = 1;
}
