#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
[[ $EUID == 0 ]] || { echo 'Run with sudo bash deploy.sh DOMAIN EMAIL'; exit 1; }
source /etc/os-release
[[ $ID == amzn && $VERSION_ID == 2023 ]] || { echo 'Amazon Linux 2023 required'; exit 1; }
DOMAIN=${1:?Domain required}; EMAIL=${2:?Certificate email required}
[[ $DOMAIN =~ ^[a-zA-Z0-9]([a-zA-Z0-9.-]*[a-zA-Z0-9])?\.[a-zA-Z]{2,}$ ]] || exit 1
SRC=$(cd -- "$(dirname -- "$0")" && pwd)
DEST=/opt/mr-anuragonline
ENV=/etc/mr-anuragonline.env
[[ ! -e $ENV && ! -e /etc/nginx/conf.d/mr-anuragonline.conf && ! -e /etc/systemd/system/mr-anuragonline.service && ! -e $DEST ]] || { echo 'Existing installation detected; refusing to overwrite secrets or data.'; exit 1; }
dnf install -y python3.11 python3.11-pip nginx certbot curl rsync
read -rsp 'NVIDIA API key: ' KEY; echo
[[ $KEY =~ ^nvapi-[a-zA-Z0-9_-]+$ ]] || { echo 'Invalid key format'; exit 1; }
PASS=$(python3.11 -c 'import secrets; print(secrets.token_urlsafe(24))')
SECRET=$(python3.11 -c 'import secrets; print(secrets.token_urlsafe(48))')
id mranurag >/dev/null 2>&1 || useradd --system --no-create-home --shell /sbin/nologin mranurag
install -d -m 755 "$DEST"
rsync -a --exclude=__pycache__ --exclude=.pytest_cache "$SRC"/{app,config,knowledge,static,deploy,requirements.txt} "$DEST/"
chown -R root:root "$DEST"
chmod -R a+rX,go-w "$DEST"
install -d -o mranurag -g mranurag -m 700 "$DEST/data"
python3.11 -m venv "$DEST/.venv"
"$DEST/.venv/bin/pip" install -r "$DEST/requirements.txt"
# The root installer uses umask 077; explicitly allow the service to read/execute its venv.
chmod -R a+rX,go-w "$DEST/.venv"
# ACME webroot avoids stopping Nginx on certificate issue or renewal.
install -d -m 755 /var/www/mr-anuragonline-acme
sed "s/__DOMAIN__/$DOMAIN/g" "$DEST/deploy/nginx-bootstrap.conf" > /etc/nginx/conf.d/mr-anuragonline.conf
nginx -t
systemctl enable --now nginx
systemctl reload nginx
certbot certonly --webroot -w /var/www/mr-anuragonline-acme --cert-name "$DOMAIN" --non-interactive --agree-tos --email "$EMAIL" -d "$DOMAIN"
printf 'NVIDIA_API_KEY=%s\nACCESS_PASSWORD=%s\nSESSION_SECRET=%s\nPUBLIC_ORIGIN=https://%s\nCOOKIE_SECURE=true\nPRODUCTION=true\n' "$KEY" "$PASS" "$SECRET" "$DOMAIN" > "$ENV"
chmod 600 "$ENV"
install -m 644 "$DEST/deploy/mr-anuragonline.service" /etc/systemd/system/mr-anuragonline.service
sed "s/__DOMAIN__/$DOMAIN/g" "$DEST/deploy/nginx.conf" > /etc/nginx/conf.d/mr-anuragonline.conf
nginx -t
systemctl daemon-reload
systemctl enable --now mr-anuragonline
systemctl reload nginx
# Use a dedicated timer rather than relying on a distribution-specific timer name.
install -m 644 "$DEST/deploy/mr-anuragonline-renew.service" /etc/systemd/system/mr-anuragonline-renew.service
install -m 644 "$DEST/deploy/mr-anuragonline-renew.timer" /etc/systemd/system/mr-anuragonline-renew.timer
systemctl daemon-reload
systemctl enable --now mr-anuragonline-renew.timer
for i in {1..300}; do curl --max-time 5 -fsS http://127.0.0.1:8000/health && break; sleep 2; done
curl --max-time 5 -fsS http://127.0.0.1:8000/health >/dev/null
curl --max-time 10 -fsS --resolve "$DOMAIN:443:127.0.0.1" "https://$DOMAIN/health" >/dev/null
printf '\nURL: https://%s\nPassword: %s\nStore password securely.\n' "$DOMAIN" "$PASS"
