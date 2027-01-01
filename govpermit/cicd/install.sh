#!/usr/bin/env bash
# CodeDeploy runs this hook on a dedicated Linux test host.
set -euo pipefail
: "${DEPLOYMENT_ID:?Missing deployment ID}"
[[ "$DEPLOYMENT_ID" =~ ^d-[a-zA-Z0-9]+$ ]]
test -s /etc/govpermit.env
command -v python3.12 >/dev/null
id govpermit >/dev/null 2>&1 || useradd --system --home-dir /var/lib/govpermit --shell /sbin/nologin govpermit
base=/opt/govpermit
release="$base/releases/$DEPLOYMENT_ID"
install -d -m 0755 "$release"
cd "$base/stage"
cp -r backend dist "$release/"
python3.12 -m venv "$release/.venv"
"$release/.venv/bin/pip" install --no-index --find-links wheels -r requirements.lock
"$release/.venv/bin/python" -m pip check
install -m 0644 govpermit.service /etc/systemd/system/govpermit.service
ln -s "$release" "$base/next-$DEPLOYMENT_ID"
mv -Tf "$base/next-$DEPLOYMENT_ID" "$base/current"
systemctl daemon-reload
systemctl enable govpermit
systemctl restart govpermit
