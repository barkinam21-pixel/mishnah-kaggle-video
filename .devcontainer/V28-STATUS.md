# Agent Cloud Pilot V28 — live deployment status

Date: 2026-12-02  
Branch: `agent-cloud-pilot-v28`

## Result

The existing GitHub Codespace `fluffy-disco-xr9x5v466q99h9qw` now has the mobile dashboard running on port **8765**. VS Code Ports verified:

- forwarded address: `https://fluffy-disco-xr9x5v466q99h9qw-8765.app.github.dev/`
- visibility: **Private**
- origin: **User Forwarded**
- running process: `python3 .devcontainer/hermes_mobile_runtime.py serve`

The service is accessible only through GitHub authentication. Port 8081 remains local-only and is not forwarded.

## V28 fixes

- Kept native `unshare --net` as the preferred isolation path.
- Added a Codespaces-compatible `LD_PRELOAD` loopback guard because the current Codespace kernel rejects network namespace creation even with sudo.
- The guard allows Unix sockets and loopback (`127/8`, `::1`) while denying external DNS and outbound connections.
- Fixed safe model archive extraction on Python 3.11, where `tarfile.extractall(filter="data")` is unavailable.
- Pinned and installed Hermes at commit `1c995639c1`.
- Verified model and llama runtime SHA-256 locks.
- Changed the live Codespace profile from 64K to 8K context. The 8 GB machine could not initialize the 64K runtime reliably; the 8K profile reached `LOCAL_MODEL_AUTHENTICATED_READY` in the live Codespace.

## Live verification evidence

- prepare completed with exit code 0
- loopback HTTP allowed
- external TEST-NET connection blocked with `EPERM`
- dashboard localhost check returned HTTP 200
- VS Code showed port 8765 as Private with the live Python process attached
- the dashboard was restarted after the Codespace reconnected

Cloud-browser policy prevented automated inspection of the authenticated `app.github.dev` page itself, so the phone form has not been falsely marked end-to-end verified in this report. The server and private forwarding are verified; an authenticated user opening the direct URL is the remaining UI observation.

## Budget

GitHub billing was checked before deployment:

- overall current metered usage: **$0.48**
- included usage: **$0.48**
- billable amount: **$0**
- Codespaces gross usage: **$0.23**
- Codespaces discount: **$0.23**
- Codespaces billable: **$0**
- Codespaces budget: **$0 / $0**, usage blocking enabled
- Actions budget: **$0 / $0**, usage blocking enabled
- GitHub AI credit usage: **$0 / $8**

No purchase, payment method, paid model, M3 change, personal-computer execution, or private user data was used.

## Remaining work

1. Open the private dashboard while signed into GitHub and submit one synthetic file-edit task.
2. Confirm Qwen starts on demand and completes plan, execution, repair, and persistence.
3. Stop and restart the Codespace, then verify the saved task is still present.
4. Improve automatic restart behavior so the dashboard returns after a Codespace restart with minimal phone interaction.
