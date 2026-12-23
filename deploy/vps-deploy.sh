#!/usr/bin/env bash
# deploy/receive.sh runs this with the verified console directory as $1.
# The GitHub workflow supplies these settings over SSH:
#   VELTE_DIR     where Velte lives, such as /opt/velte-database
#   VELTE_DOMAIN  the console's public name, such as database.macsak.ca
#   VELTE_SHA     the commit to deploy
#   VELTE_REPO    the repository to fetch it from
#   VELTE_PROJECT_URL  (optional) every project's public address, with {ref}
# Every step can run again safely. It touches only Velte's own folder, its
# PM2 entry, Docker, and its own nginx site; other sites are never edited.
set -euo pipefail
: "${VELTE_DIR:?}" "${VELTE_DOMAIN:?}" "${VELTE_SHA:?}" "${VELTE_REPO:?}"
VELTE_PROJECT_URL="${VELTE_PROJECT_URL:-}"

SCREENS="${1:?Expected the verified console export}"
APP="$VELTE_DIR/app"
STATE="$VELTE_DIR/state"
VENV="$VELTE_DIR/venv"
SERVICE=velte-database
PORT=7340
ME="$(id -un)"

step() { echo "::group::$1"; }
done_() { echo "::endgroup::"; }

# What Velte is in the middle of: projects being set up, paused or deleted,
# and running backup or restore jobs. Read-only, from the catalogue; counts
# only, since the Actions log of a public repository is public.
busy() {
  [ -f "$STATE/console.db" ] || return 0
  python3 - "$STATE/console.db" <<'PY'
import sqlite3, sys
try:
    con = sqlite3.connect("file:%s?mode=ro" % sys.argv[1], uri=True, timeout=10)
    work = con.execute(
        "select 'project ' || state, count(*) from projects"
        " where state in ('queued', 'provisioning', 'pausing', 'deleting') group by state"
        " union all select 'job ' || state, count(*) from recovery_jobs"
        " where state in ('running', 'cancelling') group by state"
    ).fetchall()
except sqlite3.Error:
    work = []
print(", ".join("%d %s" % (n, what) for what, n in work))
PY
}

# Restarting Velte stops what it is doing, so wait until it is quiet.
wait_quiet() {
  local most="$1" waited=0 now
  while :; do
    now="$(busy)"
    [ -z "$now" ] && return 0
    if [ "$waited" -ge "$most" ]; then
      echo "::error::Velte is still busy after ${waited}s ($now). Nothing was restarted; run the workflow again later."
      return 1
    fi
    echo "Waiting for Velte to finish: $now"
    sleep 15
    waited=$((waited + 15))
  done
}

step "Docker"
if ! command -v docker >/dev/null 2>&1; then
  sudo apt-get update -qq
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq docker.io docker-compose-v2
fi
sudo systemctl enable --now docker >/dev/null
id -nG "$ME" | grep -qw docker || sudo usermod -aG docker "$ME"
docker --version
sudo docker compose version
done_

step "Wait until no project is being set up"
wait_quiet 900
echo "quiet"
done_

step "Code at ${VELTE_SHA:0:7}"
sudo install -d -o "$ME" -g "$ME" -m 755 "$VELTE_DIR"
install -d -m 700 "$STATE"
if [ ! -d "$APP/.git" ]; then
  git clone --quiet "$VELTE_REPO" "$APP"
fi
git -C "$APP" fetch --quiet origin "$VELTE_SHA"
git -C "$APP" checkout --quiet --force --detach "$VELTE_SHA"
git -C "$APP" log -1 --format="%h %s"
done_

step "Python and Node packages"
[ -x "$VENV/bin/python" ] || python3.12 -m venv "$VENV"
"$VENV/bin/pip" install -q --upgrade pip
"$VENV/bin/pip" install -q -r "$APP/requirements.txt"
node --version
(cd "$APP" && npm ci --ignore-scripts --no-audit --no-fund)
done_

step "Install the tested console"
# Stage on the same filesystem. Keep the serving directory intact until the
# entire export is present and matches the checked-out commit.
(
  cd "$APP/ui"
  stage=$(mktemp -d .console.XXXXXXXXXX)
  trap '
    if [ -d "$stage/old" ] && [ ! -e out ]; then
      mv "$stage/old" out || exit 1
    fi
    rm -rf -- "$stage"
  ' EXIT
  cp -a "$SCREENS" "$stage/new"
  node scripts/check-build.mjs --check-dir "$stage/new"
  if [ -d out ]; then mv out "$stage/old"; fi
  mv "$stage/new" out
)
done_

step "PM2"
# Velte runs under the deploy user's PM2, beside the other apps. PM2's daemon
# may predate deploy's docker group, so Velte starts through `sg docker`.
RUN="$VELTE_DIR/run.sh"
cat > "$RUN" <<EOF
#!/usr/bin/env bash
export VELTE_STATE=$STATE
export VELTE_PUBLIC_URL=https://$VELTE_DOMAIN
export VELTE_PROXY_HOPS=1
export VELTE_PROJECT_URL='$VELTE_PROJECT_URL'
export PYTHONUNBUFFERED=1
export PATH=$(dirname "$(command -v node)"):/usr/local/bin:/usr/bin:/bin
cd $APP
exec sg docker -c "exec $VENV/bin/python manage.py serve --port $PORT --second-step required"
EOF
chmod 755 "$RUN"
# An earlier deploy ran Velte as a system service: take that out first.
if [ -e "/etc/systemd/system/$SERVICE.service" ]; then
  sudo systemctl disable --now "$SERVICE" >/dev/null 2>&1 || true
  sudo rm -f "/etc/systemd/system/$SERVICE.service"
  sudo systemctl daemon-reload
  echo "system service removed; PM2 runs Velte now"
fi
OWNERS="$(cd "$APP" && VELTE_STATE="$STATE" "$VENV/bin/python" - <<'PY'
import os
from pathlib import Path
from sqlalchemy import func, select
from velte.store import Store, users
store = Store(Path(os.environ["VELTE_STATE"]))
with store.db.connect() as con:
    print(con.scalar(select(func.count()).select_from(users)))
PY
)"
if [ "$OWNERS" = "0" ]; then
  echo "::warning::Velte has no members yet, so it is not started. Create the first owner on the server, then run this workflow again:"
  echo "  cd $APP && VELTE_STATE=$STATE $VENV/bin/python manage.py add-user YOUR-EMAIL --role owner"
  echo "waiting-for-owner"
else
  wait_quiet 600
  if pm2 describe "$SERVICE" >/dev/null 2>&1; then
    pm2 restart "$SERVICE" --update-env >/dev/null
  else
    pm2 start "$RUN" --name "$SERVICE" --interpreter bash --kill-timeout 15000 --time >/dev/null
  fi
  pm2 save >/dev/null
  for _ in $(seq 1 60); do
    code="$(curl -s -o /dev/null -w '%{http_code}' -H "Host: $VELTE_DOMAIN" -H "X-Forwarded-Proto: https" -H "X-Forwarded-Host: $VELTE_DOMAIN" "http://127.0.0.1:$PORT/" || true)"
    [ "$code" = "200" ] && break
    sleep 2
  done
  pm2 describe "$SERVICE" | grep -E "status|restarts|uptime" | head -3
  echo "console answers an https visit through the proxy: $code"
  if [ "$code" != "200" ]; then
    pm2 logs "$SERVICE" --lines 40 --nostream | sed -E 's/(PASSWORD|SECRET|KEY)=[^ ]*/\1=â€¦/g'
    exit 1
  fi
fi
done_

step "nginx site and certificate for $VELTE_DOMAIN"
SITE="/etc/nginx/sites-available/$VELTE_DOMAIN"
LINK="/etc/nginx/sites-enabled/$VELTE_DOMAIN"
if [ ! -e "$SITE" ]; then
  sudo tee "$SITE" >/dev/null <<EOF
# Velte console. Written once by Velte's deploy; certbot adds https below.
server {
    listen 80;
    listen [::]:80;
    server_name $VELTE_DOMAIN;

    client_max_body_size 2m;

    location / {
        proxy_pass http://127.0.0.1:$PORT;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Forwarded-For \$remote_addr;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_set_header X-Forwarded-Host \$host;
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection \$connection_upgrade;
        proxy_read_timeout 900s;
    }
}
EOF
  sudo ln -sfn "$SITE" "$LINK"
  if ! sudo nginx -t 2>/tmp/velte-nginx-test; then
    # Never leave nginx unable to reload: take Velte's site out again.
    sudo rm -f "$LINK" "$SITE"
    cat /tmp/velte-nginx-test
    exit 1
  fi
  sudo systemctl reload nginx
  echo "nginx site added"
fi
if ! sudo test -d "/etc/letsencrypt/live/$VELTE_DOMAIN"; then
  sudo certbot --nginx -d "$VELTE_DOMAIN" --non-interactive --agree-tos \
    --register-unsafely-without-email --redirect
fi
# Only nginx asks the console about Studio sign-ins, at each project's own
# address. The console checks a key too; this keeps the path off its domain.
if ! sudo grep -q "studio-gate" "$SITE"; then
  sudo cp "$SITE" /tmp/velte-site.before
  sudo sed -i 's|^    location / {|    location /studio-gate/ {\n        return 404;\n    }\n\n    location / {|' "$SITE"
  if sudo nginx -t 2>/dev/null; then
    sudo systemctl reload nginx
    echo "console site no longer passes /studio-gate/"
  else
    sudo cp /tmp/velte-site.before "$SITE"
    echo "::warning::could not add the /studio-gate/ block to $SITE"
  fi
fi
sudo nginx -t 2>&1 | tail -1
done_

step "Project addresses"
UNIT=/etc/systemd/system/velte-project-sites
if [ -n "$VELTE_PROJECT_URL" ]; then
  # Project and Studio names are long; nginx's default name table is not.
  if ! sudo nginx -T 2>/dev/null | grep -qE "^[[:space:]]*server_names_hash_bucket_size"; then
    echo "server_names_hash_bucket_size 128;" | sudo tee /etc/nginx/conf.d/velte-names.conf >/dev/null
    sudo nginx -t 2>/dev/null || sudo rm -f /etc/nginx/conf.d/velte-names.conf
  fi
  # Every minute, root keeps one nginx site and certificate per project
  # (deploy/project_sites.py): API paths for applications, and Studio behind
  # the console's sign-in.
  WANT_SERVICE="[Unit]
Description=Velte: one nginx site and certificate per project
After=network-online.target nginx.service

[Service]
Type=oneshot
Environment=VELTE_STATE=$STATE
Environment=VELTE_PROJECT_URL=$VELTE_PROJECT_URL
Environment=VELTE_PUBLIC_URL=https://$VELTE_DOMAIN
ExecStart=$VENV/bin/python $APP/deploy/project_sites.py"
  WANT_TIMER="[Unit]
Description=Velte: keep project sites current

[Timer]
OnBootSec=1min
OnUnitActiveSec=1min

[Install]
WantedBy=timers.target"
  if [ "$(sudo cat $UNIT.service 2>/dev/null || true)" != "$WANT_SERVICE" ] \
    || [ "$(sudo cat $UNIT.timer 2>/dev/null || true)" != "$WANT_TIMER" ]; then
    printf '%s\n' "$WANT_SERVICE" | sudo tee $UNIT.service >/dev/null
    printf '%s\n' "$WANT_TIMER" | sudo tee $UNIT.timer >/dev/null
    sudo systemctl daemon-reload
  fi
  sudo systemctl start velte-project-sites.service || true
  sudo journalctl -u velte-project-sites.service -n 8 --no-pager -o cat | tail -8
  sudo systemctl enable --now velte-project-sites.timer >/dev/null 2>&1
  echo "projects answer at $VELTE_PROJECT_URL"
elif [ -e $UNIT.timer ]; then
  sudo systemctl disable --now velte-project-sites.timer >/dev/null 2>&1 || true
  sudo rm -f $UNIT.service $UNIT.timer /etc/nginx/sites-enabled/velte-projects /etc/nginx/sites-available/velte-projects
  sudo systemctl daemon-reload
  sudo nginx -t && sudo systemctl reload nginx
  echo "project addresses turned off"
fi
done_
