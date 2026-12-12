#!/bin/bash
# Ensaio exclusivamente sintético, sem banco, rede TCP ou serviços existentes.
set -euo pipefail
umask 077
bin=/usr/lib/postgresql/15/bin
for tool in initdb pg_ctl psql pg_dump pg_restore createdb; do
  test -x "$bin/$tool"
done
test "$(id -u)" -ne 0
work="$(mktemp -d /tmp/reqsys-dev-restore.XXXXXXXX)"
[[ "$work" == /tmp/reqsys-dev-restore.* && -d "$work" && ! -L "$work" ]]
cleanup() {
  if [[ -f "$work/db/postmaster.pid" ]]; then
    "$bin/pg_ctl" -D "$work/db" -m fast -w stop >/dev/null 2>&1 || return 1
  fi
  rm -rf -- "$work"
}
trap cleanup EXIT
mkdir "$work/socket"
export PATH="$bin:/usr/bin:/bin" PGHOST="$work/socket" PGPORT=6547 PGUSER=reqsys_lab
unset PGSERVICE PGSERVICEFILE PGDATABASE PGPASSWORD PGPASSFILE PGOPTIONS PGHOSTADDR
initdb -D "$work/db" -U "$PGUSER" -A trust --no-locale --encoding=UTF8 >"$work/init.log"
pg_ctl -D "$work/db" -l "$work/server.log" -o "-c listen_addresses='' -c unix_socket_permissions=0700 -k $PGHOST -p $PGPORT" -w start >/dev/null
createdb reqsys_baseline
psql -X -v ON_ERROR_STOP=1 reqsys_baseline >/dev/null <<'SQL'
CREATE TABLE release_probe (id integer PRIMARY KEY, marker text NOT NULL);
INSERT INTO release_probe VALUES (1, 'baseline'), (2, 'preserve');
SQL
snapshot() {
  psql -XAt -v ON_ERROR_STOP=1 "$1" -c "SELECT id || ':' || marker FROM release_probe ORDER BY id;"
}
baseline="$(snapshot reqsys_baseline)"
pg_dump -Fc --no-owner --no-privileges -f "$work/baseline.dump" reqsys_baseline
(cd "$work" && sha256sum baseline.dump >SHA256SUMS && sha256sum -c SHA256SUMS >/dev/null)
createdb reqsys_candidate
pg_restore --exit-on-error --no-owner --no-privileges -d reqsys_candidate "$work/baseline.dump"
test "$(snapshot reqsys_candidate)" = "$baseline"
psql -X -v ON_ERROR_STOP=1 reqsys_candidate -c "UPDATE release_probe SET marker='candidate' WHERE id=1;" >/dev/null
test "$(snapshot reqsys_candidate)" != "$baseline"
test "$(snapshot reqsys_baseline)" = "$baseline"
printf 'invalid archive' >"$work/bad.dump"
if pg_restore --list "$work/bad.dump" >/dev/null 2>&1; then exit 14; fi
createdb reqsys_rollback
pg_restore --single-transaction --exit-on-error --no-owner --no-privileges -d reqsys_rollback "$work/baseline.dump"
test "$(snapshot reqsys_rollback)" = "$baseline"
test "$(psql -XAt reqsys_rollback -c 'SHOW listen_addresses;')" = ""
printf '{"pg_major":15,"native":true,"backup_checksum":true,"restored_rows":2,"baseline_preserved":true,"corrupt_archive_rejected":true,"rollback_data_match":true,"tcp_listen":false}\n'
