# Agent Cloud Pilot V18 — file engine handoff

V18 fixes the V17 file-task input path, adds file-specific OpenCode instructions, protects active work with a per-server lease, publishes a multi-file result with one atomic directory rename, verifies recovered manifests by SHA-256, and requires a model verdict with evidence that is checked against the resulting file contents.

## Codespaces installation

Work should open the existing private Codespace, fetch `agent-cloud-pilot-v18`, and run:

```sh
git switch agent-cloud-pilot-v18
git pull --ff-only
bash .devcontainer/bootstrap.sh
python3 .devcontainer/test_v17.py
python3 .devcontainer/test_v18.py
PILOT_PRIVATE_PORT_CONFIRMED=1 python3 .devcontainer/flex_dashboard.py
```

Port 8765 must remain Private. The dashboard requires `CODESPACES=true`, a non-root user, and the explicit private-port confirmation.

## Model and price gate

The deterministic regression suite performs no inference. A real free-model file task was intentionally not run in this checkpoint because the current OpenCode metadata pin is a client-side zero-price check. V16 recorded that no provider-enforced zero-spend or free-only account policy was verified. Work may run a synthetic live task only after separately confirming that provider-level protection. Do not add paid credentials, change the GitHub $0 budget, or send private files.

## Recovery model

Each running server owns its tasks with a random boot identifier. Page refreshes only read state. On a later server start, work owned by the previous process returns to the queue. If the final directory rename completed before a crash, recovery accepts it only when every manifest hash matches and records the verified goal evidence. Partial staging directories are never exposed as completed output. A corrupt final directory is quarantined before retry.
