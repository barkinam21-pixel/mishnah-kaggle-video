#!/usr/bin/env bash
# Start only the preselected version. Never switch releases or install on wake.
set -euo pipefail
umask 077
[[ ${CODESPACE_NAME:-} == fluffy-disco-xr9x5v466q99h9qw ]] || exit 0
p="$HOME/.agent-cloud-pilot-v11/hermes-go-profile"
[[ -n ${OPENCODE_GO_API_KEY:-} && -f "$p/current-chat.py" && -f "$p/pilot-chat.sqlite" ]] || exit 0
release=$(dirname "$(realpath "$p/current-chat.py")")
for required in pilot_chat.py coding_wasi_host.py coding_wasi_guest.py coding_syntax.py pilot_video.py; do
  [[ -f "$release/$required" ]] || { echo "Incomplete Hermes release: $required" >&2; exit 1; }
done
wasi=${PILOT_CODING_WASI_ROOT:-$HOME/.agent-cloud-pilot-v11/wasi-v29}
if [[ -f "$wasi/python-3.14.9-wasi_sdk-24.zip" && -f "$wasi/wasmtime-51.0.0-py3-none-manylinux1_x86_64.whl" ]]; then
  export PILOT_CODING_WASI_ROOT="$wasi"
else
  unset PILOT_CODING_WASI_ROOT
fi
script=$(realpath "$0")
cd "$p"
if [[ ${1:-} != --guard ]]; then
  nohup setsid bash "$script" --guard </dev/null >>"$p/pilot-start.log" 2>&1 &
  exit 0
fi
exec 9>chat.lock
flock -n 9 || exit 0
child=
stop_group() {
  local pid=$1
  kill -TERM -- "-$pid" 2>/dev/null || return 0
  local attempt
  for attempt in {1..20}; do
    kill -0 -- "-$pid" 2>/dev/null || return 0
    /bin/sleep .1
  done
  kill -KILL -- "-$pid" 2>/dev/null || true
}
stop_guard() {
  trap - HUP INT TERM
  local -a jobs_to_stop=()
  mapfile -t jobs_to_stop < <(jobs -pr)
  if [[ -n $child ]]; then jobs_to_stop+=("$child"); fi
  local pid
  for pid in "${jobs_to_stop[@]}"; do stop_group "$pid"; done
  for pid in "${jobs_to_stop[@]}"; do wait "$pid" 2>/dev/null || true; done
  exit 0
}
trap stop_guard HUP INT TERM
# The chat process binds 127.0.0.1:8765 before checking GitHub port privacy,
# so Codespaces can detect and forward a cold-started port. It serves HTTP 503
# to every route until the port is verified private; never wait for the port
# list here, because a stopped Codespace has no listener to forward.
failures=0
while (( failures < 3 )); do
  started=$SECONDS
  setsid python3 -I "$p/current-chat.py" &
  child=$!
  set +e
  wait "$child"
  status=$?
  set -e
  stop_group "$child"
  child=
  if (( status == 129 || status == 130 || status == 143 )); then
    exit 0
  fi
  if (( SECONDS-started >= 30 )); then
    failures=1
  else
    failures=$((failures+1))
  fi
  printf 'Chat process exited (status %s); restart %s/3.\n' "$status" "$failures" >&2
  if (( failures < 3 )); then
    sleep "$failures"
  fi
done
echo 'Chat supervisor stopped after three failed starts.' >&2
exit 1
