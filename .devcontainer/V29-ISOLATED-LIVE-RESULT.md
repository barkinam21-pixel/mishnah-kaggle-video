# V29 isolated coding live result — 2026-12-02

## Scope and exact checkout

Existing Codespace fluffy-disco-xr9x5v466q99h9qw was switched to v29-isolated-coding at ec74edb5d1c685b62255faf89eb8f5b58076742b. Read V29-ISOLATED-CODING.md first. No old nine-test regression rerun, component reinstall, container rebuild, M3 change, paid model call or personal-PC command.

## Budget checked before opening Codespace

GitHub settings/billing/budgets showed account Codespaces $0.00 / $0.00, Usage blocked. Actions, Packages and Git LFS also showed zero blocked budgets. All AI Credit SKUs has a separate $8 budget; it was not used or changed. The current-month usage page showed Dec 1 gross $0.40/billed $0 and Dec 2 gross $1.27/billed $0 at inspection time. Reporting may lag; the hard Codespaces zero budget is the financial gate, not historical usage.

## Focused tests

`python3 .devcontainer/test_v29_coding.py` ran four tests and failed with four errors. The errors include FileNotFoundError for /usr/bin/bwrap, wrapped as RuntimeError: Bubblewrap isolation unavailable. No real generated code was executed outside the required sandbox.

Further read-only capability probes:

- bubblewrap executable absent; apt-cache had no package metadata for bubblewrap.
- libseccomp2:amd64 2.5.4-1+deb12u1 is installed.
- unshare -U, -n, -p and -m each fail Operation not permitted as the normal user.
- sudo -n unshare -Urn /bin/true also fails Operation not permitted (exit 1).
- /proc/sys/user/max_user_namespaces = 31737.
- CapEff = 0000000000000000; NoNewPrivs = 0; Seccomp = 2; Seccomp_filters = 1.
- AppArmor label docker-default (enforce); apparmor_restrict_unprivileged_userns = 0.
- No docker or podman executable was found by command -v.

The outer container security boundary denies the namespace setup even as container root. The exact responsible outer policy rule is not observable here: do not claim a particular AppArmor or seccomp rule has been proven. Installing bwrap alone would not remove the independently demonstrated namespace denial. No security profile, capability, syscall filter or namespace requirement was relaxed. seccomp execution tests remain blocked by the missing outer sandbox; the installed library alone does not prove those tests pass.

## Queue and generation limits

Task 0d317420e2bb474e8f93360a5c497bbb was inspected and remains failed. This round did not requeue, modify or overwrite its history. The real Hermes/Qwen coding run was not started because isolation preflight failed.

hermes_task_bridge.py still sets max_tokens=512 for all phases. coding_tasks.MAX_REPLY=3000, MAX_FILE=32768 and MAX_FILES=8. The 512-token generation ceiling can constrain code plus tests before the reply character ceiling; actual truncation was not measured because the required sandbox is unavailable. A future change should use an explicit bounded coding token budget and report truncation/finish reason without raising planning/verification budgets unnecessarily.

## Remaining blocker and continuation

A permitted execution boundary supporting the required user/PID/network/mount/IPC/UTS namespaces and a trusted non-setuid bwrap is needed. Do not disable the outer protections or fall back to unisolated Python. A rebuilt/replaced execution architecture is a material next decision, not a completed fix in this round. Preserve existing model and Hermes installations and the exact task ID/history. Once the required boundary works, rerun only the focused coding checks, archive failed row before targeted retry, run real Hermes/Qwen, validate unseen CSV inputs and repair independently, verify passed and SHA256, then perform actual Codespace stop/start and compare persistence. No passed result, artifact verification or post-success shutdown recovery is claimed.
