# Serving Velte on a domain

Velte listens on `127.0.0.1` only, and keeps doing so when you use a domain.
A reverse proxy on the same computer accepts HTTPS from the internet and
passes requests on to Velte and to each project's gateway. Velte itself never
handles certificates.

The first half of this page covers **the console**, the second half
**projects** (their API addresses, Studio, sign-in defaults and limits).

## Settings

Set these in the environment that starts Velte (for example in
`Start-Velte.cmd`, before `manage.py` runs):

| Name | Meaning |
|---|---|
| `VELTE_PUBLIC_URL` | The console's public address, such as `https://console.example.com`. It must be https, with no path. Leave it unset to keep a 127.0.0.1-only console, which is the default. |
| `VELTE_PROXY_HOPS` | How many proxies sit in front of Velte and add `X-Forwarded-For`, `-Proto` and `-Host`. The default is 1. Velte trusts exactly that many, so a browser cannot fake its address. |

A wrong value stops Velte at start with a message, so a typo cannot leave the
console half public. When the setting is on, the start-up output shows a line
starting `Public address:`.

## What changes when `VELTE_PUBLIC_URL` is set

- Velte accepts requests for that hostname as well as `127.0.0.1` and
  `localhost`. Every other name gets 400 on every request. That check now
  happens even without the setting.
- Plain HTTP on the domain is redirected to HTTPS (page loads) or refused
  (anything that changes something).
- Over HTTPS, the sign-in cookie is called `__Host-velte_console` and is
  `Secure`, `HttpOnly`, `SameSite=Strict`, for `/`, with no `Domain`. The
  browser sends it only to the console's own HTTPS address, never to a project
  gateway or to a plain-HTTP address.
- HTTPS answers carry `Strict-Transport-Security: max-age=31536000`.
- Opening the console from this computer at `http://127.0.0.1:7340` still
  works, with its own sign-in.

## Changes that apply with or without the setting

- **Signing out ends the sign-in on the server.** Each sign-in is a row in the
  catalog (`console_sessions`). Signing out, changing the password, or being
  removed from the workspace ends it, so a copied cookie stops working too.
  After this update everyone signs in once more.
- **Sign-in limits per address.** Failed password and code checks are counted
  in any 60 seconds:
  - 12 per member from one address;
  - 100 from one address;
  - 60 per member from all addresses together;
  - 1000 overall.

  On 127.0.0.1 every request has the same address, so these are the limits
  Velte always had. Behind a proxy, one address can no longer lock every
  member out.
- **Lockout after wrong codes.** After 10 wrong second-step codes in a row,
  that member's codes (including recovery codes) are not checked for 15
  minutes. Every further 10 doubles the wait, up to a day. The count is kept in
  the catalog, so restarting Velte does not reset it. A correct code resets it.
  To clear a member's second step entirely, run:

  ```
  python manage.py second-step-off EMAIL
  ```

  This also clears the lockout.

## An example proxy (Caddy)

```
console.example.com {
	reverse_proxy 127.0.0.1:7340
}
```

Caddy gets and renews the certificate itself, redirects HTTP to HTTPS and sets
the `X-Forwarded-*` headers, so `VELTE_PROXY_HOPS=1` is right. With nginx, set
`proxy_set_header Host $host;`, `X-Forwarded-For $remote_addr;`,
`X-Forwarded-Proto $scheme;` and `X-Forwarded-Host $host;`.

Do not publish the project gateway ports (24000 and up) on the internet. Do
not open port 7340 in the firewall: only the proxy should talk to it.

## Agents on the domain

Each project's agent tools are served by the console itself, at
`https://console.example.com/mcp/REF`. The proxy above passes them on with
everything else; if a proxy only forwards some paths, it must also forward
`/mcp/`, `/oauth/` and `/.well-known/`.

- An agent signs in the way MCP clients do (OAuth 2.1 with PKCE and dynamic
  registration). Its person signs in to the console in the browser and
  chooses "Only look" or "Look and change". Velte sends the answer back only
  to an address on the person's own computer (`http://localhost` or
  `http://127.0.0.1`), so a sign-in link sent by someone else cannot hand a
  code to them.
- A token works for one member and one project. Each request checks it
  against the catalog: it stops as soon as it is ended on the Connect tab, the
  member loses the project, becomes a viewer or is removed, or the project is
  deleted. Access tokens last a day and are renewed with a refresh token that
  lasts 30 days and changes at each renewal.
- Scripts use a key made on the Connect tab. It is shown once and kept only
  as a hash.
- The tools refuse requests from web pages (any `Origin` other than the
  console's), so a page someone visits cannot drive them.
- Registration, token requests and tool calls are limited per source and per
  token.

## Projects on the domain

### Setting

| Name | Meaning |
|---|---|
| `VELTE_PROJECT_URL` | Every project's public address, with `{ref}` where the project's reference goes, such as `https://{ref}.api.example.com`. It must be https, with `{ref}` in the host name and no path. Leave it unset to keep projects on `http://127.0.0.1:<port>`, the default. |
| `VELTE_PROJECT_LIMITS` | `off` leaves out the per-project memory, process and log limits described below. On by default. |

A project's reference is the one shown on its Settings page. The proxy needs a
wildcard certificate for `*.api.example.com` (Caddy can get one through a DNS
provider plugin) or one name per project.

### What changes when `VELTE_PROJECT_URL` is set

- The project's address in the console (Connect, the S3 endpoint, the sample
  page), what agents are told, and file links rewritten after an import use
  the public address.
- At each project's next start, `SUPABASE_PUBLIC_URL`, `SITE_URL` and
  `API_EXTERNAL_URL` in its `.env` move to the public address, but only while
  they still hold the address Velte wrote. A site URL you set yourself on the
  Authentication page is kept. Unsetting the variable moves them back. Email
  links and sign-in with other services then point at the public address.
- Sign-in limits by address (Authentication, Rate limits) are turned on once
  for every project. Turning them off again on that page is kept.
- Sign-in with Google, GitHub and the like can only be turned on when email
  confirmation is on. Without confirmation, someone could sign up first with
  another person's address and keep a way into their account.
- Velte's own work (health checks, backups, imports, `manage.py connection`)
  keeps using `http://127.0.0.1:<port>`.

### Changes that apply with or without the setting

These come with gateway revision 17, so **every project's gateway restarts
once at the console's next start**, and services that gain limits are
recreated. Data, keys and passwords are untouched.

- **Studio answers this computer only.** Any request that came through a
  proxy (it carries `X-Forwarded-For` or `Forwarded`) gets 404 on Studio's
  pages and on `/velte-open`. Open Studio from the console on this computer as
  before, or through the domain as described under "Studio through the
  domain".
- **Studio cannot be framed by another site** (`X-Frame-Options: SAMEORIGIN`,
  `frame-ancestors 'self'`), and a change sent to Studio from another site's
  page is refused (403), so a page elsewhere cannot use a remembered Studio
  sign-in.
- `/velte-open` sends the browser on by path, and remembers the console's
  address for Studio's "back to projects" link only when it is on this computer
  (`http://127.0.0.1:<port>` or `http://localhost:<port>`).
- **The gateway takes a request's address from the proxy** (the last address
  in `X-Forwarded-For`), so the sign-in service's limits by address count each
  visitor on their own instead of everyone as the proxy. Only this computer can
  reach the gateway port, so no one else can set that header.
- **Limits per project.** Each service gets a memory ceiling (the database
  4 GB, the data API, sign-in, imgproxy and meta 512 MB, the rest 1 GB), a
  process limit, and log rotation (3 files of 10 MB). A ceiling set by hand in
  `compose.yml` is kept.
- **The data API returns at most 1000 rows per request** in new projects, as
  Supabase's own projects do.
- **Redirect and site addresses.** An address that is all wildcard
  (`https://**`), a wildcard top-level name (`https://app.*`), or one with a
  user name or a `javascript:`/`data:` scheme is refused.
- The sample bucket `pilot-files` takes files of up to 5 MB.

### Studio through the domain

On a server set up by `deploy/vps-deploy.sh` with both settings, Studio opens
from the console at `https://<ref>-studio.<the rest of the project address>`,
an address of its own beside the project's. It is never on the project's own
address, which serves uploaded files and Edge Functions to anyone.

- The console gives the browser a ticket that works once, within a minute,
  and never Studio's password (`velte/studiogate.py`).
- nginx sends that ticket to the console, which answers with a Studio sign-in
  cookie for that address only (`__Host-`, Secure, HttpOnly, SameSite=Lax).
- Before every Studio request nginx asks the console whether the cookie still
  holds: for workspace owners, while the console sign-in it came from holds.
  Signing out of the console ends it within 10 seconds. Only then does nginx
  add Studio's own sign-in and pass the request on.
- Only nginx can ask: the console checks a key kept in the state folder
  (`studio-gate.key`) and in root's nginx file, and the console's own site
  does not pass `/studio-gate/`.
- Studio sign-ins are kept in memory: after a console restart, open Studio
  from the console again.

On this computer, or without the settings, Studio opens as before.

### An example proxy for projects (Caddy)

Forward only the paths applications use. Studio stays off the internet even
if this list is wrong, but there is no reason to send it there.

```
*.api.example.com {
	tls {
		dns <your DNS provider> <token>
	}
	@shop host abcdefghijklmnopqrst.api.example.com
	handle @shop {
		@api path /rest/v1/* /auth/v1/* /storage/v1/* /realtime/v1/* /functions/v1/* /graphql/v1/*
		handle @api {
			reverse_proxy 127.0.0.1:24000
		}
		respond 404
	}
}
```

Use one `@name host ... / handle` pair per project, with that project's
gateway port from its Settings page.

## Not done yet (separate changes)

- Edge Functions and stored files share the project's address with the API.
  Neither answer is sandboxed: serve only functions you wrote, and keep
  buckets that take uploads from strangers private. No sign-in cookie lives on
  that address, so this does not reach the console or Studio.
- New projects still confirm sign-up emails automatically, because Velte's
  start-up check signs up test accounts. Turn email confirmation on (and set a
  mail server) on each public project's Authentication page.
