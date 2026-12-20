#!/usr/bin/env bash
set -euo pipefail
export HOME=$(mktemp -d)
trap 'rm -rf "$HOME"' EXIT
p="$HOME/.agent-cloud-pilot-v11/hermes-go-profile"
mkdir -p "$p"
touch "$p/pilot-chat.sqlite"
touch "$p"/{pilot_chat.py,coding_wasi_host.py,coding_wasi_guest.py,coding_syntax.py,pilot_video.py}
echo 'open("started","a").write("1")' > "$p/current-chat.py"
export PATH="$HOME:$PATH" OPENCODE_GO_API_KEY=dummy CODESPACE_NAME=fluffy-disco-xr9x5v466q99h9qw
printf '%s\n' '#!/bin/bash' 'if [[ ${GH_HANG:-0} == 1 ]]; then exec /bin/sleep 60; fi' 'echo "[{\"sourcePort\":8765,\"visibility\":\"$VIS\"}]"' 'exit "${GH_EXIT:-0}"' > "$HOME/gh"
printf '#!/bin/bash\nexit 0\n' > "$HOME/sleep"
chmod +x "$HOME"/{gh,sleep}
if VIS=private GH_EXIT=1 bash pilot-start.sh --guard; then echo 'FAIL: started after failed GitHub port verification'; exit 1; fi
test ! -e "$p/started"
if VIS=public bash pilot-start.sh --guard; then exit 1; fi
test ! -e "$p/started"
if timeout --kill-after=2 8 env VIS=private GH_HANG=1 PILOT_PORT_CHECK_TIMEOUT=1 bash pilot-start.sh --guard; then
  echo 'FAIL: started after stalled GitHub port verification'; exit 1
else
  test "$?" -eq 1
fi
test ! -e "$p/started"
VIS=private GH_HANG=1 PILOT_PORT_CHECK_TIMEOUT=5 bash pilot-start.sh --guard &
guard=$!
/bin/sleep .2
kill "$guard"
wait "$guard"
test ! -e "$p/started"
VIS=private flock "$p/chat.lock" bash pilot-start.sh --guard
test ! -e "$p/started"
printf '%s\n' 'import os,signal,subprocess,time' 'open("started","a").write("1")' 'worker=subprocess.Popen(["/bin/sleep","60"])' 'open("worker.pid","w").write(str(worker.pid))' 'os.kill(os.getppid(),signal.SIGTERM)' 'time.sleep(10)' > "$p/current-chat.py"
VIS=private bash pilot-start.sh --guard
test "$(cat "$p/started")" = 1
worker=$(cat "$p/worker.pid")
if kill -0 "$worker" 2>/dev/null; then
  kill "$worker" 2>/dev/null || true
  echo 'FAIL: chat worker survived guard stop'; exit 1
fi
rm "$p/started"
echo 'open("started","a").write("1")' > "$p/current-chat.py"
if VIS=private bash pilot-start.sh --guard; then echo 'FAIL: accepted three failed chat starts'; exit 1; fi
test "$(cat "$p/started")" = 111
echo 'mocked private/public, stalled CLI, duplicate lock, intentional stop and bounded restart passed'

# Reject ambiguous CLI evidence before any launch, not merely before readiness.
printf '%s\n' '#!/bin/bash' 'printf "%s\n" "$PORT_JSON"' > "$HOME/gh"
printf '%s\n' 'import sys' 'open("started","a").write("1")' 'sys.exit(143)' > "$p/current-chat.py"
check_port_evidence() {
  local name=$1 expected=$2 payload=$3 actual=reject
  rm -f "$p/started"
  PORT_JSON="$payload" bash pilot-start.sh --guard >/dev/null 2>&1 || true
  if [[ -e "$p/started" ]]; then actual=accept; fi
  if [[ $expected != "$actual" ]]; then
    printf 'FAIL port evidence %s: wanted %s got %s\n' "$name" "$expected" "$actual"
    exit 1
  fi
}
check_port_evidence valid accept '[{"sourcePort":8765,"visibility":"private"}]'
check_port_evidence unrelated-port accept '[{"sourcePort":3000,"visibility":"public"},{"sourcePort":8765,"visibility":"private"}]'
check_port_evidence public reject '[{"sourcePort":8765,"visibility":"public"}]'
check_port_evidence org reject '[{"sourcePort":8765,"visibility":"org"}]'
check_port_evidence duplicate-row reject '[{"sourcePort":8765,"visibility":"private"},{"sourcePort":8765,"visibility":"private"}]'
check_port_evidence duplicate-visibility reject '[{"sourcePort":8765,"visibility":"public","visibility":"private"}]'
check_port_evidence duplicate-sourcePort reject '[{"sourcePort":3000,"sourcePort":8765,"visibility":"private"}]'
check_port_evidence fractional-port reject '[{"sourcePort":8765.0,"visibility":"private"}]'
check_port_evidence string-port reject '[{"sourcePort":"8765","visibility":"private"}]'
check_port_evidence malformed-other-row reject '[{"sourcePort":8765,"visibility":"private"},{"sourcePort":true,"visibility":"private"}]'
check_port_evidence missing-target reject '[{"sourcePort":3000,"visibility":"private"}]'
check_port_evidence non-array reject '{"sourcePort":8765,"visibility":"private"}'
echo '12 private-port evidence cases passed'
