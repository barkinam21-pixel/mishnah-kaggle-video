#!/usr/bin/env bash
# Start only the preselected version. Never switch releases or install on wake.
set -euo pipefail
umask 077
[[ ${CODESPACE_NAME:-} == fluffy-disco-xr9x5v466q99h9qw ]] || exit 0
p="$HOME/.agent-cloud-pilot-v11/hermes-go-profile"
[[ -n ${OPENCODE_GO_API_KEY:-} && -f "$p/current-chat.py" && -f "$p/pilot-chat.sqlite" ]] || exit 0
script=$(realpath "$0")
cd "$p"
if [[ ${1:-} != --guard ]]; then
  nohup setsid bash "$script" --guard </dev/null >>"$p/pilot-start.log" 2>&1 &
  exit 0
fi
exec 9>chat.lock
flock -n 9 || exit 0
for delay in 0 4 12 30; do
  sleep "$delay"
  if gh codespace ports -c "$CODESPACE_NAME" --json sourcePort,visibility | python3 -I -c 'import sys,json;sys.exit([i["visibility"] for i in json.load(sys.stdin) if i["sourcePort"]==8765]!=["private"])'; then
    exec python3 -I "$p/current-chat.py"
  fi
done
echo 'Private port unavailable. No server started.' >&2
exit 1
