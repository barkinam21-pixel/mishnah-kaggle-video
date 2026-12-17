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
# Reject malformed or duplicated core source before running any imported checks.
python3 - "${files[@]}" <<'PY'
import ast, pathlib, sys
for filename in sys.argv[1:]:
    path=pathlib.Path(filename)
    data=path.read_bytes()
    compile(data, str(path), 'exec')
    if path.name=='pilot_chat.py':
        tree=ast.parse(data, filename=str(path))
        names=[node.name for node in tree.body if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef))]
        for name in ('requested','execute_request','dispatch','Handler'):
            if names.count(name)!=1:
                raise SystemExit('Invalid core definition count: '+name)
PY
sha256sum "${files[@]}" > SHA256SUMS
python3 -m unittest pilot_quality.Quality.test_routes
python3 -m unittest test_pilot_boundary test_pilot_entry test_pilot_reconnect
node test_pilot_launch.cjs
node test_pilot_access.cjs
python3 -m unittest test_pilot_start test_pilot_preflight
python3 -I pack_pilot_access.py Hermes-Access.zip
python3 -m unittest test_pilot_native test_pilot_owner test_pilot_switch test_pilot_quota test_pilot_game test_pilot_planning test_pilot_profile test_pilot_art test_pilot_delivery test_pilot_evidence test_pilot_recovery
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
