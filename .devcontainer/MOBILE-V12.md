# V12 mobile pilot
This is a fixed synthetic-task pilot, NOT a general autonomous agent. It is not deployed. Do not add a card or upgrade. First verify your personal GitHub Codespaces remaining included compute AND storage and a zero-dollar enforced budget (or no valid payment method). See https://github.com/settings/billing and https://docs.github.com/en/billing/concepts/product-billing/github-codespaces.
After verification only, create the smallest Codespace from this branch. The V11 bootstrap installs pinned OpenCode. Set a short idle timeout. In the browser's Ports panel forward port 8765 as Private (not Public or Organization). Confirm visibility before running:
```sh
PILOT_PRIVATE_PORT_CONFIRMED=1 python3 .devcontainer/dashboard.py
```
Open the printed HTTPS private-port URL on your phone with your GitHub login. The dashboard binds loopback only, rejects unexpected Host and invalid CSRF, but relies on the GitHub private port for authentication; never expose it publicly. It offers only a fixed synthetic repair task, no custom prompts or private data. Status is saved in SQLite. Stop the codespace when done; storage still counts. Delete only after preserving any desired state.

After a Codespace restart, `postStartCommand` starts the bounded supervisor automatically. It reuses the existing Hermes/model files and queue, prevents duplicate listeners, and records recovery output in `~/.agent-cloud-pilot-v11/hermes-supervisor.log`. Port 8765 must remain **Private**; do not forward port 8081.
Optional Hermes integration after the budget check, from the same Codespace:
```sh
bash .devcontainer/setup-hermes.sh
```
This installs a pinned Hermes in an isolated home and configures a narrow queue MCP adapter. It discovers tools but does not configure a Hermes model or launch a gateway. No arbitrary shell or task creation via MCP. The dashboard and MCP share an atomic task reservation. If an interrupted task remains reserved, do not auto-retry it. The installed Hermes model is still a separate unsolved free-provider decision. Only the V12 offline integration test uses a fake executor.
