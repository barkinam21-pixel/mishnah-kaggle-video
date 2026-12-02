# V27 — mobile UI and isolated worker

V26 run 46784371312 / job 143130429481 passed the exact red/green repair-feedback regression and V17/V18/V19 tests. Real Qwen planned, recovered after process interruption, failed independent acceptance once, generated the literal correction itself, verified and published two files with hashes (repair 23.32 seconds). It is bounded file transformation, not arbitrary development. No extra paid model. GitHub Models was retired July 30 2026 (https://docs.github.com/en/github-models); Copilot is separate and AI credit/overage eligibility cannot be read through current connector. Do not request paid review without verified budget. V27 separates the HTTP interface from the SQLite consumer; form requires no JSON, status refreshes while pending, rejects wrong host/CSRF/replay. CI uses one actual form submission, then a separate non-root loopback-only Hermes worker and checks written files and HTTP result; no real phone or private Codespace yet. No PC, M3, Work/Codex, paid inference or paid runner. CI pending. Native unrestricted tools remain disabled.

## Private Codespace deployment (not yet executed)
Use only the existing x64 Codespace. Verify the included compute AND storage, zero-dollar stop-usage budget, available RAM (at least 8 GiB available for the measured 6.6 GiB model plus headroom), and Private port 8765 in the Codespaces UI. Do not set flags without verifying. Do not forward 8081. The connector has no Codespace start/terminal/billing endpoint; use a verified cloud-browser/Work session only for this missing action. The worker must support network namespaces and sudo; if not, stop instead of removing isolation. This is a bounded session (up to five tasks, 600 seconds admission, 900-second hard worker cap), not an always-on server. Queue stored under ~/.agent-cloud-pilot-v11/mobile-v27. No private content. After checking budget and port:

```sh
 git fetch origin agent-cloud-pilot-v27
 git switch agent-cloud-pilot-v27
 export PILOT_ZERO_BUDGET_CONFIRMED=1 PILOT_PRIVATE_PORT_CONFIRMED=1
 python3 .devcontainer/hermes_mobile_runtime.py prepare && python3 .devcontainer/hermes_mobile_runtime.py serve
```

Keep the Codespace private and stop it after testing; storage may still count. CI cannot demonstrate that its networking isolation will work in Codespaces, or that phone login and private forwarding are configured. If interrupted, queued work persists within the same Codespace, not after deletion. Do not claim real mobile access until confirmed.
