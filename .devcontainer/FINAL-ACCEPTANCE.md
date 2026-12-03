# Agent Cloud Pilot — final integration acceptance

## Scope and safety

This work starts from V31 commit `a5fdac4af1c2c6c7b8916e209718e5203754c0ec` on `agent-cloud-pilot-v31-integrity`. No existing task rows, model credentials, Codespace, or user machine were accessed or changed. No model inference, Codespace startup, paid service, payment method, or GitHub Actions run was used.

V30 and V31 remain opt-in foundations, not a fully autonomous mobile agent. The existing mobile worker reaches the pinned Hermes planner, authenticated local Qwen endpoint, and explicit WASI executor through `hermes_mobile_runtime.py`; it does not connect the V31 DAG scheduler or its memory to Hermes. Workflow verification requires a trusted, deterministic verifier, which arbitrary model-generated tasks do not currently provide. Memory therefore remains explicit local storage and is not automatically inserted into prompts.

## Changes

- The mobile status page now displays bounded, HTML-escaped failure details instead of only a generic failure message.
- V31 regression coverage now races two mobile submissions using the same single-use nonce, confirms only one task is queued, and checks failure details are escaped in the rendered status page.
- V29 coding tests use a 20-second caller budget, within the runner's existing 20-second maximum, so the pinned WASI runtime can initialize in this environment. Runtime isolation, fuel, memory, output, and wall-clock guards were not relaxed.
- Added `test_workflow_wasi_e2e.py`: a two-stage synthetic CSV workflow exercises the durable V31 scheduler, the existing file-task worker, actual pinned Wasmtime/WASI code execution, a deliberately rejected implementation and repair, independent expected-output checks, manifest receipts, SQLite reopen, explicit memory persistence, and duplicate-execution refusal. Its planner is scripted; it is not live Hermes or Qwen inference.

## Verification performed

All commands ran locally against the current V31 branch. Pinned WASI artifacts were fetched from the documented public release locations and matched their pinned SHA-256 values before use.

| Check | Result |
| --- | --- |
| `python3 .devcontainer/test_v30_foundations.py` | 5 passed |
| `python3 .devcontainer/test_v31_integrity.py` | 10 passed |
| `python3 .devcontainer/test_v29_wasi.py` with `PILOT_CODING_WASI_ROOT` set | 8 passed |
| `python3 .devcontainer/test_v29_coding.py` with `PILOT_CODING_WASI_ROOT` set | 4 passed |
| `python3 .devcontainer/test_v29_profiles.py` | 5 passed |
| `python3 .devcontainer/test_v29_readiness.py` | 9 passed |
| `python3 .devcontainer/test_v27_mobile.py` | scripted HTTP-to-queue-to-worker regression passed |
| `python3 .devcontainer/test_v18.py` | lease/recovery regression passed |
| `python3 .devcontainer/test_v26_repair.py` | scripted repair regression passed |
| `python3 .devcontainer/test_workflow_wasi_e2e.py` with `PILOT_CODING_WASI_ROOT` set | 1 passed |
| `python3 -m py_compile` on changed Python files; `git diff --check` | passed |

The ordinary Bubblewrap backend could not create the required isolation in this execution environment. Its tests initially failed for that host capability, not because the sandbox was weakened or bypassed. The same coding regressions passed through the explicitly selected WASI backend; there is no fallback between backends.

The end-to-end fixture performs actual code execution in Wasmtime, but does not establish that Hermes/Qwen can generate, plan, or repair this task in a live deployment. SQLite close/reopen was checked; an actual worker process kill/restart was not performed in this session.

## OpenCode model and cost findings

On 2026-12-03, the current public `models.dev` metadata for the exact pinned OpenCode entries listed zero input and output token prices for:

- `opencode/deepseek-v4.1-flash-free`
- `opencode/mimo-v2.6-flash-free`
- `opencode/nemotron-3.5-lightning-free`

Sources: [DeepSeek metadata](https://github.com/anomalyco/models.dev/blob/dev/providers/opencode/models/deepseek-v4.1-flash-free.toml), [MiMo metadata](https://github.com/anomalyco/models.dev/blob/dev/providers/opencode/models/mimo-v2.6-flash-free.toml), [Nemotron metadata](https://github.com/anomalyco/models.dev/blob/dev/providers/opencode/models/nemotron-3.5-lightning-free.toml), and [OpenCode Console model documentation](https://opencode.ai/docs/console/models). Metadata is not proof of account eligibility or a provider-side hard no-charge guarantee. DeepSeek is described as a limited-time free offer; live catalog eligibility for this account, policy enforcement, and billing settings were not accessible. No model requests were made. The candidates remain disabled and must not be used by Hermes or another client.

## Hosting findings and remaining blockers

- The current environment cannot confirm the account's Codespaces included compute/storage balance or enforced zero-dollar spend. Existing runtime gates require operator confirmation but cannot independently verify account billing settings. Do not start or resume a Codespace until those account settings and private-port visibility are verified.
- Cloudflare Workers Free currently documents 100,000 requests/day and 10 ms CPU per invocation. That is not a suitable always-on host for a supervised Hermes/Qwen process and WASI worker. Public GitHub-hosted Actions standard runners are free for public repositories but are ephemeral jobs, not a persistent queue or worker. Neither service was deployed or invoked.
- The V31 DAG scheduler still lacks an autonomous Hermes planning/admission loop, and mobile UI does not create or resume multi-step workflows. A trusted independent verifier for general code tasks, verified account-level zero-spend controls, and a live existing-Codespace Hermes/Qwen test remain prerequisites. Until those are resolved, the full mobile autonomous-agent acceptance is blocked.

## Offline test setup

Use the pinned-archive instructions in `V29-WASI-RESULT.md`, verify both downloaded archives against the listed SHA-256 digests, then set `PILOT_CODING_WASI_ROOT` to that private directory. Run the V30/V31, V29, and V27 commands in the table above. Run the synthetic DAG check with:

```sh
PILOT_CODING_WASI_ROOT=/path/to/pinned-wasi-archives python3 .devcontainer/test_workflow_wasi_e2e.py
```

Do not treat this synthetic fixture as a live model or deployment test.
