#!/bin/bash
set -euo pipefail
umask 077
repo=/opt/sayrax/instances/rddv20v1/repos/rddv20
backup=/opt/sayrax/backups/rddv20v1/puc-main-$(date -u +%Y%m%dT%H%M%SZ)
image=$(docker inspect rddv20v1-odoo --format '{{.Config.Image}}')
network=rddv20v1_rddv20v1-net
[ -z "$(git -C "$repo" status --porcelain)" ]
mkdir -p "$backup" /tmp/puc-main-stage-a
printf '%s\n' "$backup" > /tmp/puc-main-backup-path
tar --no-same-owner -xzf /tmp/puc-main-stage-a.tar.gz -C /tmp/puc-main-stage-a
git -C "$repo" rev-parse HEAD > "$backup/previous_commit"
run_guard() {
 local mode=$1 prefix=${2:-}
 docker run --rm --name rddv20v1-puc-guard --user 0 --volumes-from rddv20v1-odoo --network "$network" -e PUC_MODE="$mode" -e PUC_ADDONS="$prefix" -v "$backup:/opt/puc-backup" -v /tmp/puc-main-deploy:/opt/puc-deploy:ro -v /tmp/puc-main-stage-a:/opt/puc-stage-a:ro --entrypoint /opt/venv/bin/python3 "$image" /opt/puc-deploy/guard.py
}
run_odoo() {
 docker run --rm --name rddv20v1-puc-update --user 0 --volumes-from rddv20v1-odoo --network "$network" -v /tmp/puc-main-stage-a:/opt/puc-stage-a:ro --entrypoint /opt/venv/bin/odoo "$image" -c /etc/odoo/odoo.conf -d rddv20v1_20 --stop-after-init --no-http --max-cron-threads=0 "$@"
}
printf 'STEP=stop\n'
trap 'status=$?; docker start rddv20v1-odoo >/dev/null || true; exit $status' EXIT
docker stop rddv20v1-odoo > "$backup/stop.log"
printf 'STEP=backup\n'
docker exec rddv20v1-postgres sh -c 'pg_dump -U "$POSTGRES_USER" -Fc rddv20v1_20' > "$backup/database.dump"
docker exec -i rddv20v1-postgres pg_restore --list < "$backup/database.dump" > "$backup/database_catalog.txt"
tar -C /var/lib/docker/volumes/rddv20v1_odoo-filestore/_data -czf "$backup/filestore.tar.gz" filestore/rddv20v1_20
tar -tzf "$backup/filestore.tar.gz" > "$backup/filestore_catalog.txt"
run_guard before /opt/puc-stage-a > "$backup/before.log" 2>&1
printf 'STEP=pull\n'
(umask 022; git -C "$repo" pull --ff-only origin main) > "$backup/pull.log" 2>&1
printf 'STEP=install_retirement\n'
run_odoo -i rdd_puc_retirement --addons-path=/opt/puc-stage-a,/opt/venv/lib/python3.12/site-packages/odoo/addons,/mnt/extra-addons/rddv20 > "$backup/install.log" 2>&1
run_guard check_installed /opt/puc-stage-a > "$backup/transfer1.log" 2>&1
printf 'STEP=update_core\n'
run_odoo -u rdd_module > "$backup/update.log" 2>&1
run_guard check_installed > "$backup/transfer2.log" 2>&1
printf 'STEP=uninstall_retirement\n'
run_guard uninstall > "$backup/uninstall.log" 2>&1
printf 'STEP=verify\n'
run_guard after > "$backup/after.log" 2>&1
printf 'BACKUP=%s\n' "$backup"
cat "$backup/verification.json"
