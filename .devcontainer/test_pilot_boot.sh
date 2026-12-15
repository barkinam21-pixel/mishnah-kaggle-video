#!/usr/bin/env bash
set -eu
export HOME=$(mktemp -d)
trap 'rm -rf "$HOME"' EXIT
p="$HOME/.agent-cloud-pilot-v11/hermes-go-profile"
mkdir -p "$p"
touch "$p/pilot-chat.sqlite"
echo 'open("started","a").write("1")' > "$p/current-chat.py"
export PATH="$HOME:$PATH" OPENCODE_GO_API_KEY=dummy CODESPACE_NAME=fluffy-disco-xr9x5v466q99h9qw
printf '%s\n' '#!/bin/bash' 'echo "[{\"sourcePort\":8765,\"visibility\":\"$VIS\"}]"' 'exit "${GH_EXIT:-0}"' > "$HOME/gh"
printf '#!/bin/bash\nexit 0\n' > "$HOME/sleep"
chmod +x "$HOME"/{gh,sleep}
if VIS=private GH_EXIT=1 bash pilot-start.sh --guard; then echo 'FAIL: started after failed GitHub port verification'; exit 1; fi
test ! -e "$p/started"
if VIS=public bash pilot-start.sh --guard; then exit 1; fi
test ! -e "$p/started"
VIS=private flock "$p/chat.lock" bash pilot-start.sh --guard
test ! -e "$p/started"
VIS=private bash pilot-start.sh --guard
test "$(cat "$p/started")" = 1
echo 'mocked private/public, CLI failure and duplicate lock passed'
