# V29 execution boundary alternative — WASI candidate (not approved for execution)

Implementation and verification results are recorded separately. [V29 WASI result](V29-WASI-RESULT.md)

## Decision and evidence
Keep the existing Hermes/Qwen installations, authenticated local model, private dashboard, SQLite queue, task ID and history. The live report at 3f077b157f08fcba642fedbaa459eba40d60df3e demonstrates that installing Bubblewrap alone cannot resolve the namespace denial. Do not change outer container security or run generated code natively.

Investigate Wasmtime with a WASI CPython guest, not Node's WASI implementation, Pyodide with a host JavaScript bridge, or a Python AST filter presented as a security boundary. This is a candidate, not a verified equivalent of Bubblewrap.

Primary references:
- https://github.com/bytecodealliance/wasmtime/blob/main/docs/security.md (capability-based filesystem and explicit imports)
- https://github.com/bytecodealliance/wasmtime-py/blob/main/wasmtime/_wasi.py (explicit env/argv, preopens and output callbacks)
- https://github.com/bytecodealliance/wasmtime-py/blob/main/wasmtime/_store.py (fuel, epoch and memory limits)
- https://github.com/brettcannon/cpython-wasi-build/releases/tag/v3.14.9 (unofficial CPython WASI build, candidate only). GitHub release metadata lists python-3.14.9-wasi_sdk-24.zip, 14,333,948 bytes, SHA256 8de7834105edef8db8a13299e2587cf8945021dd8764f2691d83bbc25129dfa2. Verify provenance, license, supported/security-patched versions, actual archive layout and digest before use. Prefer a supported, reproducible build if available; do not silently substitute a different artifact.

Chat sandbox probe: no wasmtime executable or Python package was present; an isolated pip --target attempt returned no matching distribution. No guest execution or Codespace restart occurred. This does not establish availability in Codespaces.

## Implementation and acceptance gates
1. Implement an explicit, opt-in backend behind coding_tasks.execute/preflight; keep Bubblewrap unchanged and no fallback. Missing runtime, digest mismatch, unsupported imports or failed preflight must keep coding tasks blocked. Do not mark task passed on infrastructure failure. No new CI trigger or paid service.
2. Pin and verify a maintained Wasmtime runtime and WASI CPython build. Use a fresh guest/store per attempt, explicit argv and empty guest env, no inherited stdio, host descriptors, network, HTTP, process or native extension bridges. No guest-controlled host commands. Provide only read-only stdlib and isolated task data via explicit capabilities. Never preopen home, repo, queue, model or secrets.
3. Enforce aggregate file count/bytes, output, CPU/fuel, linear memory and wall-clock bounds. Prefer a bounded in-memory virtual filesystem or an independently enforced quota on the only writable preopen; a normal temporary directory alone is not a disk quota. Use a separate host process, bounded output, sanitized diagnostics and cleanup on failure. Test runtime compatibility before claiming it works.
4. Adversarial acceptance: successful CSV computation on unseen data; read-only stdlib; denied host canary read/write, absolute/traversal/symlink escapes, host environment, socket and subprocess attempts; infinite loop, memory and aggregate disk/output exhaustion; failure must not publish artifacts. Validate output independently of guest assertions. Record actual results, not just code inspection.
5. Only after the above passes, integrate the existing candidate/repair protocol and exact manifest verification. Measure generation truncation and implement a bounded coding-specific token/reply budget if necessary, preserving smaller plan/verify limits. No increase in paid usage.
6. On the existing Codespace, verify zero blocked budget and private port before starting. Preserve task 0d317420e2bb474e8f93360a5c497bbb and archive its failed history before a targeted retry. Real Hermes/Qwen, independent unseen CSV oracle, actual repair, passed, SHA256 and actual stop/start persistence. Stop on any cost or isolation uncertainty.

## Alternative if WASI is not viable
A standard public GitHub-hosted Linux runner may be useful for bounded synthetic verification with no credentials or write permissions, subject to confirmed free eligibility and a verified sandbox. It is not a private persistent agent host; never upload personal data or queue contents. Do not create a new paid VM or change M3. Keep the existing Codespace stopped until an executable, reviewed candidate is ready.

No runtime changes, execution approval, new charges, M3 changes, or personal-PC use are implied by this decision record.
