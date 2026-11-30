#!/usr/bin/env bash
set -euo pipefail
test "${CODESPACES:-}" = true
test "$(id -u)" != 0
umask 077
root="$HOME/.agent-cloud-pilot-v11"
mkdir -p "$root"
test -x "$root/runtime/node_modules/.bin/opencode"
export HERMES_HOME="$root/hermes-data"
pin=1c995639c17da957365945abb9967d30c7cc0cca
if [ ! -x "$root/hermes-source/.hermes/bin/hermes" ]; then
  test ! -e "$root/hermes-source"
  curl -fsSL --max-time 45 "https://raw.githubusercontent.com/nousresearch/hermes-agent/$pin/scripts/install.sh" -o "$root/hermes-install.sh"
  timeout 650 bash "$root/hermes-install.sh" --commit "$pin" --dir "$root/hermes-source" --hermes-home "$HERMES_HOME" --non-interactive --skip-browser --skip-computer-use
fi
test "$(git -C "$root/hermes-source" rev-parse HEAD)" = "$pin"
bridge="$(realpath "$(dirname "$0")/queue_mcp.py")"
"$root/hermes-source/.hermes/bin/python" - "$HERMES_HOME/config.yaml" "$bridge" "$(command -v python3)" <<'PY'
import os,sys,yaml
from pathlib import Path
p=Path(sys.argv[1]);cfg=yaml.safe_load(p.read_text()) if p.exists() else {}
cfg=cfg or {}
servers=cfg.setdefault("mcp_servers",{})
entry={"command":sys.argv[3],"args":[sys.argv[2]],"env":{"HOME":os.environ["HOME"],"CODESPACES":"true"},"enabled":True,"timeout":210}
if "pilot-queue" in servers and servers["pilot-queue"]!=entry:
    raise SystemExit("Existing pilot queue configuration differs; refusing overwrite")
servers["pilot-queue"]=entry
tmp=p.with_suffix(".pilot.tmp");tmp.write_text(yaml.safe_dump(cfg));os.replace(tmp,p)
PY
timeout 60 "$root/hermes-source/.hermes/bin/hermes" mcp test pilot-queue
echo "Hermes discovery only. No Hermes model, gateway, or paid provider configured."
