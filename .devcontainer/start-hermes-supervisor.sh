#!/usr/bin/env bash
set -euo pipefail

test "${CODESPACES:-}" = "true"
test "$(id -u)" != 0
umask 077

root="${HOME}/.agent-cloud-pilot-v11"
mkdir -p "$root"
lock="$root/hermes-supervisor.lock"
log="$root/hermes-supervisor.log"
exec 9>"$lock"
flock -n 9 || exit 0

runtime="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/hermes_mobile_runtime.py"
launcher="$root/hermes-v27/install-home/.hermes/hermes-agent/.hermes/bin/hermes"

if [[ ! -x "$launcher" ]]; then
  python3 "$runtime" prepare >>"$log" 2>&1
fi

failures=0
while (( failures < 3 )); do
  if python3 "$runtime" serve >>"$log" 2>&1; then
    failures=0
  else
    failures=$((failures + 1))
    printf 'supervisor restart %s/3\n' "$failures" >>"$log"
    sleep $((failures * 2))
  fi
done

printf 'supervisor stopped after three failed starts; inspect %s\n' "$log" >&2
exit 1
