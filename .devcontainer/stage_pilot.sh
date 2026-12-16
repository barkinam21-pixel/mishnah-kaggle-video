#!/usr/bin/env bash
# Build a verified, immutable source candidate. No profile operations or cutover.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
rev=$(git rev-parse --verify HEAD)
out=$(mktemp -d)
git -C .. archive "$rev":.devcontainer | tar -xf - -C "$out"
cd "$out"
unset OPENCODE_GO_API_KEY GH_TOKEN GITHUB_TOKEN CODESPACE_NAME
export PYTHONDONTWRITEBYTECODE=1
files=(pilot_chat.py pilot_game.py pilot_quota.py pilot_media.py pilot_video.py coding_syntax.py coding_wasi_host.py coding_wasi_guest.py)
sha256sum "${files[@]}" > SHA256SUMS
python3 -m unittest test_pilot_boundary test_pilot_entry test_pilot_reconnect
node test_pilot_launch.cjs
python3 -m unittest test_pilot_switch test_pilot_quota test_pilot_game test_pilot_planning test_pilot_profile test_pilot_art test_pilot_delivery test_pilot_evidence test_pilot_recovery
python3 test_pilot_lab.py --browser
python3 test_pilot_init.py python3 -m unittest test_pilot_streaming test_pilot_intelligence test_pilot_autonomy test_pilot_voice
python3 test_pilot_init.py bash test_pilot_boot.sh
python3 test_pilot_join.py
python3 test_pilot_controls.py
python3 pilot_acceptance_offline.py --require-all
sha256sum -c SHA256SUMS
dest="$out/releases/$rev"
mkdir -p "$dest"
cp "${files[@]}" SHA256SUMS "$dest/"
(cd "$dest" && sha256sum -c SHA256SUMS)
chmod -R a-w "$dest"
echo "Verified source candidate only: $dest"
