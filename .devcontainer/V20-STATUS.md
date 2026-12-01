# V20 - real local model integration and Hermes feasibility

V19's scripted transport test passed (run 46765347316). V20 strengthens readiness: verify the local server with a random session key, reject wrong keys, verify exact model identity, and unpack the verified runtime archive into a fresh directory each launch. The real smoke task writes two synthetic files, checks exact independently specified expected content, and verifies persistence after reopening the database. It prints runtime and process memory. It does not claim open-ended agent reliability.

## One real integration test

The PR-only workflow uses a standard GitHub-hosted Linux runner in this public repo, not Codespaces. It downloads one public pinned runtime and one checksum-verified public quantization, invokes the actual local model through loopback, then removes temporary files. No artifacts, external inference requests, paid keys, or long-lived service. See https://docs.github.com/en/actions/concepts/billing-and-usage (standard public runners are free). A successful workflow alone would establish this integration on the runner, not Codespaces readiness or Hermes execution.

## Existing Codespace

Do not use a new Codespace or change the budget. Work must independently recheck current included compute and storage, $0 blocked budget, and private forwarding 8765, then stop old dashboard cleanly. Keep 8081 unforwarded. Fetch and switch to V20 without discarding changes. In the existing Codespace only, set the two confirmation flags after verification:

    PILOT_ZERO_BUDGET_CONFIRMED=1 PILOT_PRIVATE_PORT_CONFIRMED=1 python3 .devcontainer/local_cpu.py prepare
    PILOT_ZERO_BUDGET_CONFIRMED=1 PILOT_PRIVATE_PORT_CONFIRMED=1 python3 .devcontainer/local_cpu.py smoke
    PILOT_ZERO_BUDGET_CONFIRMED=1 PILOT_PRIVATE_PORT_CONFIRMED=1 python3 .devcontainer/local_cpu.py serve

Reuse verified cached weights. Stop when not needed. No provider API charge; compute/storage still count against Codespaces allowance. No new purchases or M3 changes.

## Hermes compatibility - configuration candidate, NOT a deployment

Context7 retrieved the upstream custom endpoint documentation:
https://github.com/nousresearch/hermes-agent/blob/main/website/docs/integrations/providers.md
https://github.com/nousresearch/hermes-agent/blob/main/website/docs/user-guide/configuration.md
https://github.com/nousresearch/hermes-agent/blob/main/hermes_cli/fallback_config.py

The documented custom provider has model.default, provider=custom, base_url=http://127.0.0.1:8081/v1, context_length=8192 (actual server window), and api_key supplied from an isolated runtime secret (never Git). Set fallback_providers: [] and explicitly pin every auxiliary lane to local or disable it. Do not reuse the V12 queue MCP adapter's remote OpenCode inference route. Check the exact installed pinned Hermes revision before configuring: upstream docs recommend at least 64k tokens for general agent use, so an 8k CPU session may not be adequate. No Hermes chat/gateway/tool access until outbound network restrictions, isolated credentials, local-only auxiliary routes, and bounded tool permissions are validated. Do not silently enlarge the context or machine size. Use the bounded file engine if Hermes fails its context/resource gate.

Hermes has NOT been installed or called in V20. The local model test is independent of Hermes. Work should install/use Hermes only if the practical runtime and strict no-external-inference gate both succeed.

Container network check: the assistant's sandbox cannot resolve GitHub or Hugging Face, so it cannot download the weights locally. The available GitHub connector does not expose existing Codespace shell access or billing controls.
