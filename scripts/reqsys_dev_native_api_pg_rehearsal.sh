set -euo pipefail
umask 077
export PATH=/usr/lib/postgresql/15/bin:/usr/bin:/bin
p="$(mktemp -d /tmp/reqsys-pg-api.XXXXXXXX)"
test -d "$p" && test ! -L "$p"
cleanup(){ if test -f "$p/db/postmaster.pid"; then pg_ctl -D "$p/db" -m fast -w stop >/dev/null || return 1; fi; }
trap cleanup EXIT
trap 'exit 0' TERM INT
unset PGHOST PGHOSTADDR PGPORT PGSERVICE PGPASSWORD PGDATABASE PGOPTIONS PGUSER
mkdir "$p/sock"
initdb -D "$p/db" --auth-local=trust --auth-host=scram-sha-256 -U reqsys_probe --no-locale -E UTF8 > "$p/init.log"
pg_ctl -D "$p/db" -l "$p/pg.log" -o "-c listen_addresses='' -c unix_socket_permissions=0700 -k $p/sock -p 56547" -w start >/dev/null
export PGHOST="$p/sock" PGPORT=56547 PGUSER=reqsys_probe
createdb reqsys_original
psql -Xv ON_ERROR_STOP=1 reqsys_original -c "CREATE TABLE recovery_marker(id integer PRIMARY KEY); INSERT INTO recovery_marker VALUES(567453);" >/dev/null
pg_dump -Fc -f "$p/synthetic.dump" reqsys_original
createdb reqsys_candidate
pg_restore --exit-on-error --single-transaction -d reqsys_candidate "$p/synthetic.dump"
test "$(psql -XAt reqsys_candidate -c 'SELECT id FROM recovery_marker')" = "567453"

export PROBE_SOURCE="${REQSYS_BACKEND:?caminho do backend aprovado}" PROBE_MODULES="${REQSYS_MODULES:?caminho dos módulos do laboratório}"
test "$(tr -d '\r' < "$PROBE_SOURCE/app/main.py" | git hash-object --stdin)" = 9783f32487040098173d0bddbf2db625884ba264
cat > "$p/probe.py" <<'PROBE'
import json, os, sys, secrets, logging
from pathlib import Path
root=Path(os.environ["PROBE_SOURCE"]).resolve()
state=Path(os.environ["PGHOST"]).parent
modules=os.environ["PROBE_MODULES"]
port=os.environ["PGPORT"]
for k in list(os.environ):
    if k not in {"PATH","HOME","LANG","LC_ALL"}: del os.environ[k]
os.environ.update(DATABASE_URL=f"postgresql+psycopg2://reqsys_probe@/reqsys_candidate?host={state}/sock&port={port}", APP_ENV="development", GITHUB_SHA="a05e64bbc58a15314b42cfa9314f1d415535b05b", OTEL_SDK_DISABLED="true", JWT_SECRET_KEY=secrets.token_hex(32))
def audit(event,args):
    if event in {"socket.connect","socket.bind"} and not (isinstance(args[1],str) and args[1].startswith(str(state)+"/sock/")):
        raise PermissionError("only synthetic PostgreSQL socket allowed")
    if event=="socket.getaddrinfo": raise PermissionError("DNS disabled")
sys.addaudithook(audit)
logging.disable(logging.CRITICAL)
os.chdir(state)
sys.path[:0]=[str(root),modules]
from fastapi.testclient import TestClient
from app.main import app,engine
from sqlalchemy import text
with TestClient(app) as client:
    statuses={p:client.get(p).status_code for p in ("/api/runtime/liveness","/api/runtime/readiness","/health","/api/runtime/build-info")}
    assert all(v==200 for v in statuses.values()), statuses
    with engine.connect() as conn:
        assert conn.execute(text("SELECT id FROM recovery_marker")).scalar_one() == 567453
    assert client.get("/api/runtime/build-info").json()["data"]["build_sha"] == os.environ["GITHUB_SHA"]
print(json.dumps({"native_linux":True,"restored_marker_verified":True,"statuses":statuses,"db":"PostgreSQL15","tcp":False}))

PROBE
timeout 35 python3 -B "$p/probe.py"
test "$(psql -XAt reqsys_original -c 'SELECT id FROM recovery_marker')" = "567453"
