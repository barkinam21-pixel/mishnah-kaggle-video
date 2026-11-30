#!/usr/bin/env bash
set -euo pipefail
if [[ "${CODESPACES:-}" != "true" ]] || [[ "$(id -u)" == 0 ]]; then
  echo "Refusing: requires non-root GitHub Codespaces session."
  exit 2
fi
umask 077
pilot="$HOME/.agent-cloud-pilot"
mkdir -p "$pilot"/{home,bin}
clean=(env -i "HOME=$pilot/home" "PATH=$PATH" "LANG=C.UTF-8" "XDG_CONFIG_HOME=$pilot/home/config" "XDG_DATA_HOME=$pilot/home/data" "XDG_CACHE_HOME=$pilot/home/cache")
echo "Installing OpenCode only; no API keys, model requests, or public ports."
timeout 180 "${clean[@]}" npm install --prefix "$pilot" --no-audit --no-fund @opencode/cli
"${clean[@]}" "$pilot/node_modules/.bin/opencode" --version
timeout 60 "${clean[@]}" "$pilot/node_modules/.bin/opencode" models || echo "Model catalog unavailable; no inference attempted."
curl -fsSL --max-time 40 https://raw.githubusercontent.com/nousresearch/hermes-agent/main/scripts/install.sh -o "$pilot/hermes-install.sh"
bash -n "$pilot/hermes-install.sh"
echo "Hermes installer downloaded and syntax checked only; no execution."
echo "OpenCode binary: $pilot/node_modules/.bin/opencode"
echo "Stop the Codespace when finished. No service started."
