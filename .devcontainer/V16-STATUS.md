# Agent Cloud Pilot V16 — operational readiness checkpoint

**State: BLOCKED before deployment. No active Codespace or phone workspace was started.**

## Verified from the repository and GitHub Actions

- V15 branch head: `cf6bede1243d32144c5cccb81a242e4c41030caf`.
- V15 workflow run `46540096040` completed successfully.
- V15 includes a bounded text-task pipeline and a Codespaces-only mobile dashboard.
- Its CI performs one bounded live text task through OpenCode's named free model, in GitHub-hosted CI with synthetic examples. The mobile UI tests use scripted responses.
- `hermes_price_policy.py` is an offline request-body prototype; it is not wired to Hermes or an OpenRouter API call.
- `setup-hermes.sh` installs Hermes and its queue MCP adapter, then verifies MCP discovery. It explicitly does not configure or exercise Hermes inference.
- The V15 README requires checking the account's Codespaces compute and storage allowance and a zero spending limit (or no valid payment method) before creating a Codespace. No account billing status is recorded in the repository.

## V16 work that must happen before calling this an active system

1. Verify the GitHub account's Codespaces compute and storage allowance and the account-level spending protection. Do not create a Codespace until this is confirmed.
2. Start the smallest Codespace with private port forwarding only; verify mobile access and task persistence in the actual Codespace.
3. Integrate an actual provider-enforced zero-cost route for OpenCode and Hermes. The current offline policy check is not evidence of a live guard. Never store keys in Git; do not proceed if the provider's zero-spend cap and free-only routing cannot be verified.
4. Keep model inputs synthetic/public until a local-only path exists. Do not send private files or their contents to external models.
5. Run one bounded end-to-end task in the real private Codespace, inspect the saved result, and stop the Codespace. Keep Mishnah episode production out of scope.

## Current blockers

- The cloud browser reached GitHub's sign-in page before billing could be inspected. The sign-in handoff did not complete, and the browser control became unavailable. Account billing is therefore **unknown**.
- The selected execution environment failed to start (`environment_offline`), so no local checkout or test runner is available in this turn.
- No provider credentials were entered, no Codespace was created, and no model request was made from a Codespace.

This checkpoint records the verified state; it is not a completion claim.