# Agent Cloud Pilot V16 — operational readiness checkpoint

**State: an active private Codespace and phone-sized task dashboard are running. One synthetic live-model task completed and was verified. Full independent-system goal remains incomplete.**

## Verified in GitHub and the live Codespace

- V15 branch head: `cf6bede1243d32144c5cccb81a242e4c41030caf`.
- V15 workflow run `46540096040` completed successfully.
- GitHub billing page showed the Codespaces spending budget at **$0 spent of $0; Usage blocked**. The month-to-date metered usage was offset by included usage discounts. No billing setting, payment method, or subscription was changed.
- Created Codespace `fluffy-disco-xr9x5v466q99h9qw` on `agent-cloud-pilot-v16`. Browser workspace confirmed `CODESPACES=true`, OpenCode installed, and Hermes absent.
- The task dashboard runs on port 8765, bound to localhost in the Codespace and forwarded with GitHub Codespaces visibility set to **Private**. Dashboard host validation limits requests to its generated Codespaces host and localhost.
- Submitted synthetic examples only (lowercase text and replace spaces with hyphens). The dashboard returned a persisted `passed` record with model-generated plan and bounded operation pipeline; all three examples passed. No private files, user data, or credentials were sent.
- The task invocation used V15's anonymous OpenCode free-model route. The V15 route pins free model metadata, validates its price snapshot, isolates the OpenCode environment, and disables tool use for this bounded task. This is evidence of a successful live synthetic task, not provider-level billing enforcement.
- VS Code Copilot chat was not used. Mishnah episode production was not started.

## Verified limitations and remaining work

- `hermes_price_policy.py` remains an offline request-body prototype. Hermes is not installed in this Codespace; no Hermes inference or Hermes↔OpenCode integration was verified.
- There is no live provider-side zero-spend key limit or free-only route configured for either agent. OpenCode's free-model metadata check is client-side and is not a provider billing cap.
- The $0 Codespaces budget is configured as **Usage blocked**. The dashboard and task ran under available included usage; keep the budget unchanged. GitHub's billing display reported a small month-to-date metered amount offset by included usage discounts. No payment method was added and no additional payment was made.
- The active private dashboard is available while this Codespace and its process remain running. GitHub's idle timeout is 30 minutes, so this is not an always-on host.
- Task execution is restricted to the existing bounded arithmetic/text operations. Arbitrary isolated file editing and a general natural-language work engine have not been delivered.
- One end-to-end synthetic task passed. It does not establish reliability across other task types or privacy-safe use of user files.

## Next gates

1. Find a practical persistent phone-accessible host that cannot incur charges under the user's current account; Codespaces can host a live session but its idle timeout and included-usage limits constrain continuous operation.
2. Configure and verify a genuine provider-enforced zero-spend/free-only policy before wiring any external model keys. Do not put secrets in Git or the Codespace repository; do not send private inputs to models.
3. Install and connect Hermes only after the provider cap is verified, then test its real inference through the MCP task queue.
4. Extend the bounded engine toward isolated, user-approved file operations with durable checkpoints and recovery.
5. Keep Mishnah episode production out of scope until the infrastructure gates pass.

This is a verified operational checkpoint, not a claim that the full V16 goal is complete.
