// Makes a project's signing key pair and its publishable and secret API keys.
// The same recipe as the pinned upstream release's own key script, so every
// service accepts the result. The project's signing secret arrives on standard
// input and the new values leave as one line of JSON. Nothing is logged.
import crypto from "node:crypto";

let secret = "";
for await (const chunk of process.stdin) secret += chunk;
secret = secret.trim();
if (secret.length < 32) {
  console.error("A signing secret of at least 32 characters is required.");
  process.exit(1);
}

const { privateKey } = crypto.generateKeyPairSync("ec", { namedCurve: "P-256" });
const pair = privateKey.export({ format: "jwk" });
const kid = crypto.randomUUID();

// The existing secret stays in both sets, so keys and sessions issued before
// this point keep working.
const shared = {
  kty: "oct",
  k: Buffer.from(secret).toString("base64url"),
  alg: "HS256",
};
const curve = { crv: pair.crv, x: pair.x, y: pair.y };
const signing = [
  { kty: "EC", kid, use: "sig", key_ops: ["sign", "verify"], alg: "ES256", ext: true, ...curve, d: pair.d },
  shared,
];
const checking = {
  keys: [
    { kty: "EC", kid, use: "sig", key_ops: ["verify"], alg: "ES256", ext: true, ...curve },
    shared,
  ],
};

function sign(role) {
  const issued = Math.floor(Date.now() / 1000);
  const part = (value) => Buffer.from(JSON.stringify(value)).toString("base64url");
  const body =
    part({ alg: "ES256", typ: "JWT", kid }) +
    "." +
    part({ role, iss: "velte", iat: issued, exp: issued + 5 * 365 * 24 * 3600 });
  const signature = crypto
    .sign("SHA256", Buffer.from(body), { key: privateKey, dsaEncoding: "ieee-p1363" })
    .toString("base64url");
  return body + "." + signature;
}

function opaque(prefix) {
  const start = prefix + crypto.randomBytes(17).toString("base64url").slice(0, 22);
  const check = crypto
    .createHash("sha256")
    .update("supabase-self-hosted|" + start)
    .digest("base64url")
    .slice(0, 8);
  return start + "_" + check;
}

process.stdout.write(
  JSON.stringify({
    SUPABASE_PUBLISHABLE_KEY: opaque("velte_publishable_"),
    SUPABASE_SECRET_KEY: opaque("velte_secret_"),
    ANON_KEY_ASYMMETRIC: sign("anon"),
    SERVICE_ROLE_KEY_ASYMMETRIC: sign("service_role"),
    JWT_KEYS: JSON.stringify(signing),
    JWT_JWKS: JSON.stringify(checking),
  }) + "\n",
);
