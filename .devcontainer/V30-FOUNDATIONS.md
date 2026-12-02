# V30 foundations — isolated development branch

Base: 2ee2de3c2ea856509f74da95153864a23f070970. V29 live acceptance remains outstanding. No changes to existing worker, dashboard, runtime, task or Codespace. No new workflow or PR. No external inference, purchases, or PC commands.

## Research and implementation
Read current models.dev OpenCode TOML entries through GitHub:
- https://github.com/anomalyco/models.dev/blob/dev/providers/opencode/models/deepseek-v4.1-flash-free.toml
- https://github.com/anomalyco/models.dev/blob/dev/providers/opencode/models/mimo-v2.6-flash-free.toml
- https://github.com/anomalyco/models.dev/blob/dev/providers/opencode/models/nemotron-3.5-lightning-free.toml

All three declare schema 2, zero text input/output/cache-read cost, the same OpenCode chat endpoint, and no deprecated status. DeepSeek and MiMo declare 200k context and 32k output; Nemotron's entry does not declare those limits. Qwen3.6 Plus Free and North Mini Code Free were excluded because their metadata marks them deprecated. These are candidate metadata facts, not benchmarks or proof of live free availability. No provider calls were made. The exact Git blob pins and catalog membership are enforced in free_models.py. No automatic fallback or new dispatch route is enabled. Before integrating with FreePlanner, verify actual anonymous free eligibility, CLI policy enforcement, no credentials/fallback, provider terms and a hard no-charge boundary. External prompts must be synthetic and must not contain memory or personal data. The local Qwen route remains the default live route.

workflow_state.py implements an opt-in durable DAG on the existing flexible SQLite queue. At most six ordered steps, explicit dependency artifact bindings, atomic child admission, one outstanding child per workflow, restart reconciliation, manifest hash checks, and a trusted independent semantic verifier before downstream admission. No automatic retries of failed children. Existing worker can consume the fixed input.txt/note.txt child format; no dashboard or supervisor wiring has been enabled. The verifier must be supplied by trusted application code, not the model. This is a bounded foundation, not a general agent. A failed verifier blocks the graph. No claim of arbitrary project correctness or long-running service availability.

Explicit user-confirmed local notes are persisted by scope/key in the same SQLite database, with bounded storage and explicit retrieval/deletion. No automatic memory extraction or model prompt injection. Do not put secrets or personal data into the public repo. This is not cross-chat ChatGPT memory. No private database has been created or accessed in this round.

## Verification status
Added five focused offline unittest methods in test_v30_foundations.py: durable dependencies/reopen, duplicate admission prevention, artifact tampering, semantic rejection, invalid plans, explicit note persistence and price metadata gate. They have NOT been executed in this chat: user restricted execution to regular chat and GitHub and no new charges. No CI trigger added. Run python3 .devcontainer/test_v30_foundations.py in an already-authorized zero-cost environment before any integration. Inspect existing worker queue limits and verify concurrent admission/recovery before exposing to the mobile UI. The original V29 task must be completed and independently verified before deploying V30.

Next: focused tests, synthetic multi-step real local Hermes workflow, durable local memory retrieval policy, and explicit free model benchmark only after verified no-charge eligibility. Keep V29 branch intact.
