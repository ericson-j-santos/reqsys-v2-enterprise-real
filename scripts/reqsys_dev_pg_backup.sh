#!/usr/bin/env bash
# PostgreSQL DEV local: copy with a read-only identity, verify in a private cluster.
set -euo pipefail
umask 077
die(){ printf '%s\n' "$1" >&2; exit 2; }
[[ $# == 3 ]] || die 'usage: reqsys_dev_pg_backup.sh PROFILE_DIRECTORY CUSTODY_DIRECTORY RETENTION_RECIPIENT_FINGERPRINT'
profile=$(realpath -e -- "$1"); custody=$(realpath -e -- "$2"); key=$3
[[ "$key" =~ ^([A-F0-9]{40}|[A-F0-9]{64})$ ]] || die 'RECIPIENT_INVALID'
for d in "$profile" "$custody"; do
    [[ -d "$d" && -O "$d" && "$(stat -c %a "$d")" == 700 ]] || die 'PRIVATE_DIRECTORY_REQUIRED'
done
for f in source.socket source.port source.db source.user source.identity pgpass; do
    [[ -f "$profile/$f" && ! -L "$profile/$f" && -O "$profile/$f" &&
       "$(stat -c %a "$profile/$f")" == 600 ]] || die 'SOURCE_PROFILE_INCOMPLETE'
done
IFS= read -r host < "$profile/source.socket"
IFS= read -r port < "$profile/source.port"
IFS= read -r db < "$profile/source.db"
IFS= read -r user < "$profile/source.user"
IFS= read -r expected < "$profile/source.identity"
[[ "$host" =~ ^/[a-zA-Z0-9_./-]+$ && -S "$host/.s.PGSQL.$port" &&
   "$port" =~ ^[1-9][0-9]{0,4}$ && "$port" -le 65535 &&
   "$db" =~ ^[a-zA-Z0-9_]+$ && "$user" =~ ^[a-zA-Z0-9_]+$ &&
   "$expected" =~ ^[0-9]{16,22}$ ]] || die 'SOURCE_PROFILE_INVALID'
[[ $(id -u) != 0 ]] || die 'NON_ROOT_REQUIRED'
export PATH=/usr/lib/postgresql/15/bin:/usr/bin:/bin
for cmd in initdb pg_ctl pg_dump pg_restore psql createdb gpg sha256sum; do
    command -v "$cmd" >/dev/null || die 'REQUIRED_TOOL_MISSING'
done
unset PGHOST PGPORT PGUSER PGDATABASE PGPASSWORD PGOPTIONS PGHOSTADDR PGSERVICE PGSERVICEFILE PGSSLMODE PGSSLROOTCERT PGAPPNAME
export PGPASSFILE="$profile/pgpass" PGCONNECT_TIMEOUT=5 LC_ALL=C
src=( -h "$host" -p "$port" -U "$user" -d "$db" -w )
gpg --batch --list-secret-keys "$key" >/dev/null 2>&1 || die 'CUSTODY_DECRYPTION_KEY_MISSING'
(( $(df -Pk -- "$custody" | awk 'END {print $4}') >= 1048576 )) || die 'CUSTODY_SPACE_LOW'
# Plaintext only in a bounded RAM workspace, never in the final custody folder.
[[ $(stat -f -c %T /dev/shm) == tmpfs ]] || die 'RAM_WORKSPACE_REQUIRED'
work=$(mktemp -d /dev/shm/reqsys-dev-pg.XXXXXXXX)
staged=''
cleanup(){
    if [[ -f "$work/db/postmaster.pid" ]]; then
        pg_ctl -D "$work/db" -m immediate -w stop >/dev/null 2>&1 || return 1
    fi
    [[ "$work" == /dev/shm/reqsys-dev-pg.* && -d "$work" && ! -L "$work" ]] && rm -rf -- "$work"
    [[ -z "$staged" ]] || rm -f -- "$staged"
}
trap cleanup EXIT
trap 'exit 2' INT TERM
src_sql(){ PGOPTIONS='-c default_transaction_read_only=on -c statement_timeout=30000' psql -XAtq -v ON_ERROR_STOP=1 "${src[@]}" "$@"; }
ident=$(src_sql -c "SELECT system_identifier FROM pg_control_system()" 2>/dev/null) || die 'SOURCE_IDENTITY_NOT_VERIFIABLE'
[[ "$ident" == "$expected" ]] || die 'SOURCE_IDENTITY_MISMATCH'
major=$(src_sql -c "SELECT current_setting('server_version_num')::int / 10000" 2>/dev/null) || die 'SOURCE_VERSION_UNKNOWN'
[[ "$major" == 15 ]] || die 'SOURCE_VERSION_MISMATCH'
size=$(src_sql -c "SELECT pg_database_size(current_database())" 2>/dev/null) || die 'SOURCE_SIZE_UNKNOWN'
free=$(df -Pk /dev/shm | awk 'END {printf "%.0f\n", $4 * 1024}')
[[ "$size" =~ ^[0-9]+$ && "$free" =~ ^[0-9]+$ ]] || die 'RAM_CAPACITY_UNKNOWN'
(( size <= 268435456 && free > 4 * size )) || die 'RAM_CAPACITY_INSUFFICIENT'
inventory="SELECT n.nspname, c.relname, c.relkind FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE c.relkind IN ('r','p','S','v','m','f') AND n.nspname NOT IN ('pg_catalog','information_schema') AND n.nspname NOT LIKE 'pg_%' ORDER BY 1,2,3"
src_sql -c "$inventory" >"$work/source.objects" 2>/dev/null || die 'SOURCE_INVENTORY_FAILED'
[[ -s "$work/source.objects" ]] || die 'SOURCE_EMPTY'
PGOPTIONS='-c default_transaction_read_only=on -c lock_timeout=5000' timeout 180 pg_dump "${src[@]}" -Fc --no-owner --no-acl -f "$work/source.dump" 2>"$work/dump.log" || die 'BACKUP_CAPTURE_FAILED'
pg_restore --list "$work/source.dump" >/dev/null 2>&1 || die 'ARCHIVE_INVALID'
mkdir "$work/sock"
initdb -D "$work/db" --auth-local=trust --auth-host=reject --no-locale -E UTF8 -U restore_probe >"$work/init.log" 2>&1
pg_ctl -D "$work/db" -l "$work/postgres.log" -o "-c listen_addresses='' -c unix_socket_permissions=0700 -k $work/sock -p 56549" -w start >/dev/null 2>&1
local_pg=( -h "$work/sock" -p 56549 -U restore_probe -w )
createdb "${local_pg[@]}" restored
pg_restore "${local_pg[@]}" -d restored --single-transaction --exit-on-error --no-owner --no-acl "$work/source.dump" 2>"$work/restore.log" || die 'RESTORE_FAILED'
psql "${local_pg[@]}" -d restored -XAtq -v ON_ERROR_STOP=1 -c "$inventory" >"$work/restored.objects"
cmp -s "$work/source.objects" "$work/restored.objects" || die 'RESTORE_INVENTORY_MISMATCH'
stamp=$(date -u +%Y%m%dT%H%M%SZ)
staged=$(mktemp "$custody/.reqsys-dev-backup.XXXXXXXX")
gpg --batch --yes --trust-model always --recipient "$key" --output "$staged" --encrypt "$work/source.dump" 2>"$work/gpg.log" || die 'ENCRYPTION_FAILED'
gpg --batch --decrypt "$staged" 2>"$work/gpg-read.log" | cmp -s "$work/source.dump" - || die 'ENCRYPTED_READBACK_FAILED'
# No overwrite; same-volume link commits only the validated encrypted object.
final="$custody/reqsys-dev-$stamp-${staged##*.}.pgdump.gpg"
ln -- "$staged" "$final" || die 'CUSTODY_COMMIT_FAILED'
sha=$(sha256sum < "$final"); sha=${sha%% *}
printf '{"status":"backup_restored","time_utc":"%s","encrypted_sha256":"%s","bytes":%s,"schema_inventory_match":true,"source_read_only":true,"encrypted_readback_verified":true}\n' "$stamp" "$sha" "$(stat -c %s "$final")"
