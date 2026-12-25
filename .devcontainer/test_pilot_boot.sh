#!/usr/bin/env bash
set -euo pipefail
export HOME=$(mktemp -d)
trap 'rm -rf "$HOME"' EXIT
p="$HOME/.agent-cloud-pilot-v11/hermes-go-profile"
mkdir -p "$p"
touch "$p/pilot-chat.sqlite"
touch "$p"/{pilot_chat.py,coding_wasi_host.py,coding_wasi_guest.py,coding_syntax.py,pilot_video.py}
export PATH="$HOME:$PATH" OPENCODE_GO_API_KEY=dummy CODESPACE_NAME=fluffy-disco-xr9x5v466q99h9qw
# Even when GitHub reports no forwarded port, the supervisor must launch the chat.
# The chat binds 8765 first and serves 503 until the port is verified private.
printf '%s\n' '#!/bin/bash' 'echo "[]"' > "$HOME/gh"
chmod +x "$HOME/gh"
cat > "$p/current-chat.py" <<'PY'
import os,time
open("started","a").write("1")
open("worker.pid","w").write(str(os.getpid()))
time.sleep(60)
PY
bash pilot-start.sh --guard &
guard=$!
for _ in {1..60}; do [[ -f "$p/started" ]] && break; /bin/sleep .1; done
test -f "$p/started"
test "$(cat "$p/started")" = 1
worker=$(cat "$p/worker.pid")
kill "$guard" 2>/dev/null || true
wait "$guard" 2>/dev/null || true
if kill -0 "$worker" 2>/dev/null; then
  kill "$worker" 2>/dev/null || true
  echo 'FAIL: chat worker survived guard stop'; exit 1
fi
rm -f "$p/started" "$p/worker.pid"
flock "$p/chat.lock" bash pilot-start.sh --guard
test ! -e "$p/started"
cat > "$p/current-chat.py" <<'PY'
import os,signal,subprocess,time
open("started","a").write("1")
worker=subprocess.Popen(["/bin/sleep","60"])
open("worker.pid","w").write(str(worker.pid))
os.kill(os.getppid(),signal.SIGTERM)
time.sleep(10)
PY
bash pilot-start.sh --guard
test "$(cat "$p/started")" = 1
worker=$(cat "$p/worker.pid")
if kill -0 "$worker" 2>/dev/null; then
  kill "$worker" 2>/dev/null || true
  echo 'FAIL: chat worker survived guard stop'; exit 1
fi
rm -f "$p/started" "$p/worker.pid"
cat > "$p/current-chat.py" <<'PY'
open("started","a").write("1")
PY
if bash pilot-start.sh --guard; then echo 'FAIL: accepted three failed chat starts'; exit 1; fi
test "$(cat "$p/started")" = 111
rm -f "$p/started"
env -u OPENCODE_GO_API_KEY bash pilot-start.sh --guard || true
test ! -e "$p/started"
echo 'supervisor starts without pre-forwarded port, duplicate lock, intentional stop, bounded restart passed'
