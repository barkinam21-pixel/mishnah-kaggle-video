> Live update 2026-12-03: the actual small Hermes/Qwen/WASI accept passed, and real whole-Codespace stop/start persistence was verified. The two larger required CSV tasks failed independent final acceptance, so deployment is NOT READY. See [final live evidence and exact blockers](FINAL-LIVE-DEPLOYMENT-2026-12-03.md) and [raw evidence](evidence/final-live-2026-12-03/README.md). Earlier readiness sections below are historical.

# Agent Cloud Pilot — final integration acceptance

## Independent acceptance and existing installation

The current phone workflow form requires one to three user-authored synthetic input/output acceptance cases. The final child must publish `main.py`. After the model's verdict, the worker runs `main.py` with the published Python sources and each case's fresh `input.txt`/`note.txt` in the same explicitly selected sandbox. Host code compares exact output bytes (UTF-8 strings); the model's verdict or a model-written test cannot substitute for these checks. Cases are excluded from model prompts, and an independent failure goes through the existing single repair attempt. The manifest contains the test-set digest and count; the scheduler requires that receipt before marking a new tested workflow complete, including after recovery. Old workflows without cases remain explicitly model-verified only. Sample tests do not prove general correctness and do not provide arbitrary command, dependency, or filesystem support.

The current worker limits the serialized intermediate workspace to 5,000 characters before admitting the next step, surfacing oversized work as a workflow failure rather than queuing an unusable task. `serve` checks port 8765 through `gh codespace ports` before startup and before each request and fails closed on public, missing, or unverifiable visibility. In addition, it generates a fresh random dashboard password on startup; the phone must authenticate as `pilot` with the password displayed in the private terminal. Never share that password or enter it on an untrusted site; use only the printed GitHub HTTPS private-port URL. The password is not persisted and changes on restart. GitHub private-port authentication remains mandatory; the separate password protects requests even during a visibility-change race. The supervisor stops after three consecutive failed workers rather than restarting indefinitely.

**Existing Codespace only, after independently verifying zero-spend controls, remaining included compute/storage, and private port visibility in GitHub settings:** the following single command uses the existing pinned installation and verified local model/llama archives. It performs no installation or download, runs WASI preflight, starts a local authenticated Qwen/Hermes worker in the existing isolation, uses a disposable synthetic queue rather than the existing task queue, performs independent unseen-case checks, and exits. It does not start the phone dashboard or automatically deploy anything.

```sh
PILOT_ZERO_BUDGET_CONFIRMED=1 PILOT_PRIVATE_PORT_CONFIRMED=1 PILOT_CODING_WASI_ROOT="$HOME/.agent-cloud-pilot-v11/wasi-v29" python3 .devcontainer/hermes_mobile_runtime.py accept
```

The confirmation variables are operator attestations, **not** automatic proof of billing protection. The command checks the exact pinned Hermes commit, existing model/llama hashes, the explicit WASI archives, local model authentication and context, network isolation, private port, and worker limits. Missing assets or unverifiable controls fail closed. It never opens the existing mobile queue. On success it prints `HERMES_WASI_INDEPENDENT_ACCEPTANCE_PASS`; preserve the output and do not interpret a failure as a pass. It has not been run in the existing Codespace in this session.

On 2026-12-03, the official [Qwen3 repository](https://github.com/QwenLM/Qwen3) identified Hugging Face and ModelScope as official distribution channels. Normal DNS lookups for `huggingface.co` and `modelscope.cn` both failed here, while `github.com` and `files.pythonhosted.org` resolved. No DNS override, alternate resolver, proxy bypass, new model endpoint, or third-party mirror was used. The existing pinned artifact is a particular GGUF conversion and no identical verified alternative was established. Qwen weights and the Hermes runtime are absent in this environment, so live inference was not performed. Reuse the already-installed assets where available; do not silently substitute a different model.

Focused checks after this change: `python3 .devcontainer/test_acceptance.py` passed ten tests, and `test_autonomous.py` passed nine with pinned WASI, including actual worker termination/recovery and independent synthetic acceptance. Those tests use scripted model responses; they are not a live model trial. V31 mobile integrity, V27 mobile and V26 repair regressions also passed.

## Connected mobile workflow (PR #33 follow-up)

The active `hermes_mobile_runtime.py` worker now consumes mobile multi-step workflows through `mobile_queue.run_worker`. `HermesPlanner` asks the existing loopback-only Qwen route for a bounded JSON plan of one to four sequential steps. Each child uses the existing coding executor and publishes its artifacts atomically; the next step receives those files. Plans, child identities, artifact hashes, progress and a snapshot of selected notes are saved in the same private SQLite queue. The scheduler checks child specifications and receipts before continuing. The model's goal verdict is **not** independent verification, and the UI explicitly says so.

The phone's `/workflow` form accepts a synthetic goal, `input.txt`, `note.txt` and an optional memory scope. `/memory` manages explicitly confirmed synthetic notes, with revision-checked updates/deletion. Only notes in the selected scope whose key or value shares a word with the goal are included; up to three notes and 1,200 serialized bytes are snapshotted at submission. They are treated as untrusted task data, not permissions or instructions. They are not sent to external providers. The local queue remains limited to 20 retained workflows, five active workflows and eight files per step. Existing model prompt, file-size, token and time limits still apply.

After an actual worker interruption, the exclusive worker lock and existing file-task recovery reconcile the old task and resume the same workflow. The WASI host also requests a Linux parent-death signal and checks its parent identity, so it cannot continue running after its worker dies. A failed child does not retry automatically: the phone can request one bounded retry, keeping the old child row and an audit record. Integrity failures require investigation. A text-only worker leaves these workflows queued. The supervisor must remain available for automatic continuation; no always-on host was deployed or verified.

Focused validation: `PILOT_CODING_WASI_ROOT=/path/to/pinned-wasi-archives python3 .devcontainer/test_autonomous.py` passed nine cases, including HTTP submission and replay rejection, scoped memory snapshot, adapter routing with a scripted Hermes stand-in, actual termination of a separate worker process while a child was reserved, automatic recovery using the same task ID, cross-step code import in real Wasmtime/WASI, completed-artifact tampering detection, and bounded explicit retry. A separate interrupted-worker case confirmed that its WASI host exits. The process-recovery test uses a scripted planner, **not** live Hermes/Qwen. V29 WASI (8), V30 (5), V31 (10), V29 profile (5), V27 mobile and V26 repair regressions passed after the changes.

The pinned Hermes source was fetched at `1c995639c17da957365945abb9967d30c7cc0cca`, but its runtime and local Qwen weights are not installed here. The documented Qwen download and `hf-mirror.com` both failed DNS resolution, and Python 3.14 required by the pinned Hermes runtime is not installed. Therefore no real Hermes/Qwen workflow or live semantic acceptance was run. No paid inference, Codespace, M3, personal machine, billing change or service deployment was used. This workflow is connected in code but must not be presented as production-ready or independently verified until a real model run and independent validation succeed in an authorized zero-cost environment.

## Earlier V31 acceptance record

## Scope and safety

This work starts from V31 commit `a5fdac4af1c2c6c7b8916e209718e5203754c0ec` on `agent-cloud-pilot-v31-integrity`. No existing task rows, model credentials, Codespace, or user machine were accessed or changed. No model inference, Codespace startup, paid service, payment method, or GitHub Actions run was used.

At this checkpoint V30 and V31 were opt-in foundations, not a fully autonomous mobile agent. The V31 DAG scheduler still requires a trusted independent verifier and is unchanged. The later connected mobile workflow above uses a separate bounded sequential scheduler and explicit memory snapshots; it does not claim independent semantic verification.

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
- The V31 DAG scheduler itself is not connected to the mobile worker; see the later sequential integration above. A trusted independent verifier for general code tasks, verified account-level zero-spend controls, and a live Hermes/Qwen test remain prerequisites. Until those are resolved, full mobile autonomous-agent acceptance is blocked.

## Offline test setup

Use the pinned-archive instructions in `V29-WASI-RESULT.md`, verify both downloaded archives against the listed SHA-256 digests, then set `PILOT_CODING_WASI_ROOT` to that private directory. Run the V30/V31, V29, and V27 commands in the table above. Run the synthetic DAG check with:

```sh
PILOT_CODING_WASI_ROOT=/path/to/pinned-wasi-archives python3 .devcontainer/test_workflow_wasi_e2e.py
```

Do not treat this synthetic fixture as a live model or deployment test.
