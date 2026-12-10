#!/bin/bash
set -euo pipefail
umask 077
backup=/opt/sayrax/backups/rddv20v1/puc-qa-$(date -u +%Y%m%dT%H%M%SZ)
mkdir -p "$backup"
printf '%s\n' "$backup" > /tmp/puc-qa-backup-path
docker exec rddv20v1-postgres sh -c 'pg_dump -U "$POSTGRES_USER" -Fc rddv20v1_tiers_test' > "$backup/clone.dump"
docker exec -i rddv20v1-postgres pg_restore --list < "$backup/clone.dump" > "$backup/clone_catalog.txt"
docker cp /tmp/puc-stage-a rddv20v1-odoo:/tmp/puc-stage-a
docker cp /tmp/puc-stage-b rddv20v1-odoo:/tmp/puc-stage-b
docker cp /tmp/puc_qa_probe.py rddv20v1-odoo:/tmp/puc_qa_probe.py
docker exec -e PUC_ADDONS=/tmp/puc-stage-a -e PUC_STAGE=prepare rddv20v1-odoo python3 /tmp/puc_qa_probe.py
docker exec -e PUC_ADDONS=/tmp/puc-stage-a -e PUC_STAGE=before rddv20v1-odoo python3 /tmp/puc_qa_probe.py
printf 'QA_BACKUP=%s\n' "$backup"
