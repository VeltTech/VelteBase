// Builds dist/ from src/index.js: one file each for import and require, with
// the open-source client bundled in, one file of types, and the notices of
// everything bundled.
// Run: npm install && npm run build
import { build } from "esbuild";
import { execFileSync } from "node:child_process";
import { existsSync, readFileSync, rmSync, writeFileSync } from "node:fs";

rmSync("dist", { recursive: true, force: true });
const shared = {
  entryPoints: ["src/index.js"],
  bundle: true,
  platform: "neutral",
  mainFields: ["module", "main"],
  conditions: ["import", "module", "default"],
  target: "es2022",
  legalComments: "none",
  // Only Node older than 22 lacks a WebSocket of its own; live changes there
  // need the ws package beside the app.
  external: ["ws"],
  logLevel: "warning",
  metafile: true,
};
const made = await build({ ...shared, format: "esm", outfile: "dist/index.mjs" });
await build({ ...shared, format: "cjs", outfile: "dist/index.cjs" });

// Types: the bundled client's own, gathered into one file.
const INLINED = [
  "@supabase/supabase-js",
  "@supabase/postgrest-js",
  "@supabase/auth-js",
  "@supabase/storage-js",
  "@supabase/functions-js",
  "@supabase/realtime-js",
  "iceberg-js",
  "@types/phoenix",
];
execFileSync(
  process.execPath,
  [
    "node_modules/dts-bundle-generator/dist/bin/dts-bundle-generator.js",
    "--no-check",
    "--no-banner",
    "--external-inlines",
    ...INLINED,
    "-o",
    "dist/index.d.ts",
    "src/types.ts",
  ],
  { stdio: ["ignore", "ignore", "inherit"] },
);

// What an editor shows while someone writes code is part of the product, so
// the explanations speak of Velte and of this package. Names that code
// depends on are left as they are, except the client's own type, which is
// also kept under its old name.
const comment = /^\s*(\/\*\*|\*|\/\/)/;
const elsewhere = /supabase\.com|supabase\.github\.io|github\.com\/supabase/;
let types = readFileSync("dist/index.d.ts", "utf8").replace(/\r\n/g, "\n");
types = types
  .split("\n")
  .filter((line) => !(comment.test(line) && elsewhere.test(line) && !/\*\//.test(line)))
  .map((line) => {
    if (!comment.test(line)) return line;
    return line
      .replace(/@supabase\/[a-z-]+/g, "velte-client")
      .replace(/https:\/\/[a-z]+\.supabase\.co/g, "http://127.0.0.1:24000")
      .replace(/wss:\/\/[a-z]+\.supabase\.co/g, "ws://127.0.0.1:24000")
      .replace(/\bSUPABASE_/g, "VELTE_")
      .replace(/\bSupabase\b/g, "Velte")
      .replace(/\bsupabase\b(?![-/])/g, "velte");
  })
  .join("\n")
  .replace(/\bSupabaseClientOptions\b/g, "VelteClientOptions")
  .replace(/\bSupabaseClient\b/g, "VelteClient");

// The bundler gives two helper types of different packages the same new name
// when they are word for word the same. One of each is enough.
const helpers = new Map();
types = types
  .split("\n")
  .filter((line) => {
    const helper = line.match(/^type ([\w$]+\$\d+)(?:<[^=]*>)? = .*;$/);
    if (!helper) return true;
    const same = line.replace(/\$\d+/g, "");
    if (!helpers.has(helper[1])) return helpers.set(helper[1], same), true;
    if (helpers.get(helper[1]) !== same)
      throw new Error("Two different types are both named " + helper[1]);
    return false;
  })
  .join("\n");

// One browser type gained a stricter toJSON() than the sign-in types expect.
const passkey = "> extends PublicKeyCredential {";
if (types.split(passkey).length !== 2) throw new Error("The passkey type moved.");
types = types.replace(passkey, '> extends Omit<PublicKeyCredential, "toJSON"> {');

// Two of Node's types are named in file uploads. They are described here so
// that the package needs no other package to be type-checked.
types =
  "/** A Node Buffer is a Uint8Array, which is all that an upload needs of it. */\n" +
  "type Buffer = Uint8Array;\n" +
  "declare namespace NodeJS {\n" +
  "\t/** A stream of a file being read, as Node's fs.createReadStream returns. */\n" +
  "\tinterface ReadableStream {\n" +
  "\t\treadable: boolean;\n" +
  "\t\tread(size?: number): unknown;\n" +
  "\t}\n" +
  "}\n" +
  types;

types +=
  "\n/** The same client under the name older code may use. */\n" +
  "export { VelteClient as SupabaseClient };\n" +
  "export type { VelteClientOptions as SupabaseClientOptions };\n";
writeFileSync("dist/index.d.ts", types);

// The notice of every package whose code is inside the bundle.
const bundled = new Set();
for (const file of Object.keys(made.metafile.inputs)) {
  const found = file.match(/node_modules\/((?:@[^/]+\/)?[^/]+)\//);
  if (found) bundled.add(found[1]);
}
let notices =
  "velte-client bundles the open-source software listed below. Each is used\n" +
  "under its own license, reproduced here as its authors require.\n";
for (const name of [...bundled].sort()) {
  const folder = "node_modules/" + name + "/";
  const info = JSON.parse(readFileSync(folder + "package.json", "utf8"));
  const file = ["LICENSE", "LICENSE.md", "LICENSE.txt", "license"].find((each) =>
    existsSync(folder + each),
  );
  notices +=
    "\n" + "-".repeat(72) + "\n" + name + " " + info.version + " (" + info.license + ")\n\n" +
    (file ? readFileSync(folder + file, "utf8").replace(/\r\n/g, "\n").trim() : "License: " + info.license) +
    "\n";
}
writeFileSync("LICENSE", notices);
console.log("bundled:", [...bundled].sort().join(", "));
