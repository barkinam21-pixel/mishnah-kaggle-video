# Agent Cloud Pilot: OpenCode Go, opt-in only

Base: PR #33, commit 63f44513e861198ec67254edf8b626ead58d26df. Do not merge or replace the running offline worker. M3, the pinned Hermes/Qwen/Coder installation, actual queue, game launchers, and voices are untouched.

## What is added

`opencode_go_accept.py` provides the existing planner's `ask(phase, data)` interface using the official Go Chat Completions endpoint, only DeepSeek V4.1 Flash, one stable session identifier, a named user agent, no tools or fallback, and at most five attempted model POSTs for the entire disposable CSV workflow. Check all three allowance meters before each POST and stop at 90% or if the response is missing/invalid. Extra Usage remains an owner-confirmed Console setting, not something the usage endpoint can prove. No claim of automatic zero-spend verification. No scheduled polling or automatic reruns.

The entrypoint submits one fixed synthetic CSV sorting task to a temporary queue, runs the existing WASI executor, and requires the existing independent acceptance receipt and exact output checks. Real user input, memory, existing queue, and expected acceptance outputs are not sent to Go. No new installs or downloads. The Go credential must be explicitly provided to the authorized cloud environment via secure secret configuration; never paste into chat, commit, transfer from an existing auth store, or log it. The key is removed from process environment before model generation and kept only in the trusted planner. Generated Python runs under the existing WASI executor with its restricted environment. The external planner is intentionally separate from native offline Hermes; it does not weaken the latter's socket/network gates.

## Live acceptance prerequisites (not yet verified)

- Existing non-root x64 Codespace; check current included compute/storage and blocked overage budget. Do not start a stopped Codespace until verified.
- Port 8765 remains private; existing required WASI archives are present.
- Extra Usage OFF and Global region enabled in Go workspace; scoped key configured securely as `OPENCODE_GO_API_KEY` in that Codespace.
- Use a separate checkout of this branch, not the running checkout, and do not configure a background supervisor yet.

From that checkout:

```sh
PILOT_ZERO_BUDGET_CONFIRMED=1 PILOT_PRIVATE_PORT_CONFIRMED=1 PILOT_GO_EXTRA_USAGE_OFF_CONFIRMED=1 PILOT_CODING_WASI_ROOT="$HOME/.agent-cloud-pilot-v11/wasi-v29" python3 .devcontainer/opencode_go_accept.py
```

Only run once after checking prerequisites. Confirmations are operator attestations. Successful output must contain `"pass": true`, at most five POSTs, and two independent unseen cases. A response-model alias, endpoint rejection, truncated JSON, missing usage data, insufficient runtime, or incomplete workflow is a blocker, not a reason to relax the gates. No live Go request or end-to-end queue test was performed in the cloud when preparing this branch. Focused local validation: Python compilation, allowance/response/route validation using synthetic data (10 checks). Previous Windows Go coding+MCP tests passed; they do not prove Hermes or cloud acceptance.

## Native Hermes path

OpenCode officially supports Hermes v0.21.6+ for Go session headers; its Console CLI setup requires v0.22.6+. See https://opencode.ai/docs/console/harnesses/hermes/ and https://opencode.ai/docs/console/go/. Use a separately installed, version-verified Hermes profile, not the pinned offline installation. Official manual setup is `hermes model`, select `opencode-go`, use a securely entered personal Go key, and select `deepseek-v4.1-flash`. Do not choose `opencode-zen` (pay-as-you-go). Use only synthetic coding material for the first cloud acceptance, no MCP credentials or private task data, with tool and auxiliary routes reviewed first. Never send the user's offline queue to a new provider. Do not run the Console setup command against the existing profile. Native Hermes acceptance remains blocked until the separate authorized cloud installation and scoped key can be verified. The new direct Go planner is not a native Hermes live run.

No M3, active cloud worker, user machine, billing settings, or live model calls were modified/performed by this branch. The new code is not deployed.
