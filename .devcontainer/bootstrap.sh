#!/usr/bin/env bash
set -euo pipefail
test "${CODESPACES:-}" = true
test "$(id -u)" != 0
umask 077
root="$HOME/.agent-cloud-pilot-v11"
mkdir -p "$root/runtime" "$root/install-home"
env -i HOME="$root/install-home" PATH="$PATH" LANG=C.UTF-8 npm install --prefix "$root/runtime" --no-audit --no-fund @opencode/cli@2.4.3
"$root/runtime/node_modules/.bin/opencode" --version
python3 -c 'import tomllib,sqlite3'
echo 'Ready. No model calls, public ports, or paid credentials.'
