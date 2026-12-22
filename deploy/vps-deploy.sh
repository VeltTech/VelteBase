#!/usr/bin/env bash
# Deploys Velte on the VPS. The GitHub workflow runs it over SSH as the deploy
# user, with these set:
#   VELTE_DIR     where Velte lives, such as /opt/velte-database
#   VELTE_DOMAIN  the console's public name, such as database.macsak.ca
#   VELTE_SHA     the commit to deploy
#   VELTE_REPO    the repository to fetch it from
# Every step can run again safely. It touches only Velte's own folder, its
# service, Docker, and its own nginx site; other sites are never edited.
set -euo pipefail
: "${VELTE_DIR:?}" "${VELTE_DOMAIN:?}" "${VELTE_SHA:?}" "${VELTE_REPO:?}"

APP="$VELTE_DIR/app"
STATE="$VELTE_DIR/state"
VENV="$VELTE_DIR/venv"
SERVICE=velte-database
PORT=7340
ME="$(id -un)"

step() { echo "::group::$1"; }
done_() { echo "::endgroup::"; }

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

step "Console screens"
(cd "$APP/ui" && npm ci --no-audit --no-fund && npm run build)
done_

step "Service"
NODE_DIR="$(dirname "$(command -v node)")"
UNIT="/etc/systemd/system/$SERVICE.service"
WANTED="$(cat <<EOF
[Unit]
Description=Velte database platform (console and worker)
After=network-online.target docker.service
Wants=network-online.target docker.service

[Service]
User=$ME
Group=$ME
SupplementaryGroups=docker
WorkingDirectory=$APP
Environment=VELTE_STATE=$STATE
Environment=VELTE_PUBLIC_URL=https://$VELTE_DOMAIN
Environment=VELTE_PROXY_HOPS=1
Environment=PYTHONUNBUFFERED=1
Environment=PATH=$NODE_DIR:/usr/local/bin:/usr/bin:/bin
ExecStart=$VENV/bin/python manage.py serve --port $PORT --second-step required
Restart=always
RestartSec=5
NoNewPrivileges=true

[Install]
WantedBy=multi-user.target
EOF
)"
if [ "$(sudo cat "$UNIT" 2>/dev/null || true)" != "$WANTED" ]; then
  printf '%s\n' "$WANTED" | sudo tee "$UNIT" >/dev/null
  sudo systemctl daemon-reload
  echo "service file written"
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
  sudo systemctl enable "$SERVICE" >/dev/null 2>&1
  sudo systemctl restart "$SERVICE"
  for i in $(seq 1 60); do
    code="$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$PORT/" || true)"
    [ "$code" = "200" ] && break
    sleep 2
  done
  echo "console answers on 127.0.0.1:$PORT: $code"
  if [ "$code" != "200" ]; then
    sudo journalctl -u "$SERVICE" -n 40 --no-pager | sed -E 's/(PASSWORD|SECRET|KEY)=[^ ]*/\1=…/g'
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
sudo nginx -t 2>&1 | tail -1
done_
