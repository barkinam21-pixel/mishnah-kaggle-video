#!/usr/bin/env bash
# Build a verified, immutable source candidate. No profile operations or cutover.
set -euo pipefail
umask 077
mode=${1:-}
if [[ $# -gt 1 || ( -n "$mode" && "$mode" != --offline-only ) ]]; then
    echo "Usage: $0 [--offline-only]" >&2
    exit 2
fi
cd "$(dirname "$0")"
rev=$(git rev-parse --verify HEAD)
out=$(mktemp -d)
git -C .. archive "$rev":.devcontainer | tar -xf - -C "$out"
cd "$out"
unset OPENCODE_GO_API_KEY GH_TOKEN GITHUB_TOKEN CODESPACE_NAME
export PYTHONDONTWRITEBYTECODE=1
files=(pilot_chat.py pilot_game.py pilot_quota.py pilot_media.py pilot_video.py coding_syntax.py coding_wasi_host.py coding_wasi_guest.py)
# Freeze every release/access/owner package input, not only server sources.
package_inputs=("${files[@]}" pilot_launch.py pilot_switch.py pilot_owner.py
    HERMES-ACCESS-HE.md HERMES-OWNER.md pack_pilot_access.py install_hermes.cmd
    hermes_access/open.js
    hermes_access/manifest.json)
package_hashes=$(sha256sum "${package_inputs[@]}")
readonly package_hashes
# Verify the guard itself, then reject malformed or duplicated candidate source.
python3 pilot_source_guard.py --self-test
python3 pilot_source_guard.py "${files[@]}"
sha256sum "${files[@]}" > SHA256SUMS
release_manifest_hash=$(sha256sum SHA256SUMS)
readonly release_manifest_hash
verify_stage_inputs() {
    printf '%s\n' "$package_hashes" "$release_manifest_hash" | sha256sum -c -
}
python3 -m unittest pilot_quality.Quality.test_routes
# Run the offline reasoning regressions before any browser-dependent checks.
python3 test_pilot_init.py python3 -m unittest test_pilot_streaming test_pilot_intelligence test_pilot_routing test_pilot_semantics test_pilot_recall test_pilot_adaptive test_pilot_autonomy test_pilot_voice
python3 -m unittest test_pilot_boundary test_pilot_entry test_pilot_reconnect test_pilot_deploy test_pilot_renew test_live_usage_parser test_pilot_final_eval
node test_pilot_launch.cjs
node test_pilot_access.cjs
python3 -m unittest test_pilot_start test_pilot_preflight
python3 -m unittest test_pilot_native test_pilot_owner.Owner test_pilot_switch test_pilot_quota test_pilot_game test_pilot_planning test_pilot_profile test_pilot_art test_pilot_delivery test_pilot_evidence test_pilot_recovery
python3 test_pilot_init.py bash test_pilot_boot.sh
python3 pilot_acceptance_offline.py --require-all
if [[ "$mode" == --offline-only ]]; then
    python3 test_pilot_lab.py
    verify_stage_inputs
    echo "Offline checks passed only (browser checks NOT run; no release packages): $out"
    exit 0
fi
python3 test_pilot_access_browser.py
python3 test_pilot_init.py python3 test_access_extension.py
python3 -m unittest test_pilot_owner.OwnerBrowser
python3 test_pilot_lab.py --browser
python3 test_pilot_join.py
python3 test_pilot_shortcut.py
python3 test_pilot_receipt.py
python3 test_pilot_init.py python3 test_pilot_drafts.py
python3 test_pilot_controls.py
python3 test_pilot_init.py python3 test_rpg_reader.py
verify_stage_inputs
python3 -I pack_pilot_access.py Hermes-Access.zip
dest="$out/releases/$rev"
mkdir -p "$dest"
cp "${files[@]}" SHA256SUMS "$dest/"
(cd "$dest" && sha256sum -c SHA256SUMS)
chmod -R a-w "$dest"
echo "Verified source candidate only: $dest"
python3 - "$rev" <<'PY'
import hashlib,sys,zipfile,pathlib
ref=sys.argv[1]
root=pathlib.Path('releases')/ref
with zipfile.ZipFile('Hermes-Owner.zip','x',zipfile.ZIP_DEFLATED) as z:
    for file in ('pilot_owner.py','pilot_quota.py','pilot_switch.py','HERMES-OWNER.md'):z.write(file)
    for file in root.iterdir():z.write(file)
    z.writestr('candidate.sha256',hashlib.sha256((root/'SHA256SUMS').read_bytes()).hexdigest())
    for file,action in [('Open','--open'),('Check','')]:
        z.writestr(file+'.cmd','@echo off\r\ncd /d "%~dp0"\r\npy -I pilot_owner.py '+action+'\r\nif errorlevel 1 pause\r\n')
print('Owner package',pathlib.Path('Hermes-Owner.zip').absolute())
PY
