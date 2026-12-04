# Agent Cloud Pilot

The current bounded Hermes mobile workflow, memory and recovery behavior is documented in [FINAL-ACCEPTANCE.md](FINAL-ACCEPTANCE.md). The instructions below describe the older V11 fixture, not the current worker. Neither path establishes a zero-charge hosting environment; do not start a Codespace or expose a dashboard based on this document.

## V11 — browser-based pilot (historical)
Before creating a Codespace, verify that this is a personal account, the Codespaces budget is zero with stop-usage enabled (or no valid payment method exists), and included compute AND storage remain. Do not add a card or upgrade. The repository cannot enforce account billing.
Choose the smallest 2-core Codespace, short idle timeout, and keep all ports private. No server is launched. From the browser terminal:
```sh
python3 .devcontainer/pilot.py new
python3 .devcontainer/pilot.py status
python3 .devcontainer/pilot.py run TASK_ID
```
Only a fixed synthetic fixture is sent; no private data, arbitrary prompt, shell tool, or paid credentials. A task is atomically reserved before any execution. A failed or interrupted reservation is not retried automatically. The SQLite file survives stop/start of the same Codespace but not deletion; this is not a permanent host. Stop the Codespace when done; storage still counts until deleted. Do not start Hermes or expose any service in this pilot.
