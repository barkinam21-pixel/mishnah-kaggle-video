# Syntax diagnostics and free-model assessment — 2026-12-03

Base: 4093a21c5a59d2084922c40f1fe3767837f37733, PR #33. The latest live workflow 802d6740a117484f9277b11f5c100657 failed its parser child a1af426f518b40239d8686869dd979e2 twice with SyntaxError; its exact source is not in that commit. Earlier public synthetic queue evidence shows a literal backslash+n following a continuation in main.py, repeated during repair. This proves a prior escape-related failure, not the exact cause of the latest parser.py error. The previous evidence remains unchanged.

A structural gap was confirmed: the previous WASI host iterated only selected script steps; a no-step source export could bypass compilation. The new shared helper compiles all bounded .py inputs, without executing them, in the selected interpreter inside the existing WASI or Bubblewrap sandbox. The WASI host sends a compile-only request when no script is selected. Its guest returns the unchanged workspace if valid. The Bubblewrap bootstrap compiles before writing or starting scripts. Both launchers combine only trusted repository bootstrap source, never generated source, in their Python -c argument. No sandbox permission, fuel, memory, deadlines, model route, call cap or retry cap is increased. No automatic rewrite or semantic fix is performed. The first rejected source produces a bounded diagnostic with file, line, column, error and escaped excerpt. The repair prompt explicitly targets this location and distinguishes actual source line breaks from string escapes. Repeated identical syntax diagnostics are marked in history without assuming identical source or clearing earlier failures. Hidden acceptance still sanitizes script exceptions and compares exact outputs. Compilation is not semantic verification; runtime-generated code after the final step is not proven correct.

## New local checks
- test_syntax_preflight.py: 8/8 passed on local CPython (compile-only tests).
- test_syntax_bootstrap.py: 5/5 passed using local CPython executing trusted combined bootstrap code in temporary directories; invalid source and compile-only paths only, no generated program executed.
- py_compile of the helper, both bootstrap files and the two test files passed.
- test_syntax_native.py adds 3 opt-in tests for the existing pinned WASI backend; not run here. The actual host launcher and full sandbox integration have not been tested. No old test suites were rerun.
- The ChatGPT container could not resolve github.com, so exact tested source blobs are checked against the committed GitHub blobs. No Work, Codex, Codespace startup, user PC, M3, model inference or new paid service was used.

## OpenCode candidate review (read only)
Official pricing: https://opencode.ai/docs/console/models/ ; official anonymous use: https://opencode.ai/ ; official public catalog: https://opencode.ai/docs/console/api/models/ . Retrieved current public model metadata on branch dev of anomalyco/models.dev, all five below have schema 2, zero input/output and cache-read prices. Exact blob hashes are evidence for review only; they do not authorize provider activation.

| OpenCode ID | Reviewed metadata blob | Notes |
| --- | --- | --- |
| opencode/deepseek-v4.1-flash-free | 52b5ae61d0617d1125e30e7ea16328800667fe96 | existing pinned model, base 1017, 200k context/32k output, structured output, first synthetic comparison candidate |
| opencode/flint-40b-free | 426dd157df56050a8f70c90838900237318fc7c8 | structured output, 65,536 output limit; data-retention caveat |
| opencode/mimo-v2.6-flash-free | 914e09d811e04db991408607ca6914e6afaf1e36 | 200k context/32k output; metadata does not assert structured output |
| opencode/nemotron-3.5-lightning-free | f2848145930465edac0f79a54055673adbc67ca1 | structured output; NVIDIA trial only, no personal or confidential data |
| opencode/hy4-flash-free | 88f0effc2437dd04495fcdd95e285e02aa6fb01d | reasoning metadata; structured output not asserted |

Metadata URL pattern: https://github.com/anomalyco/models.dev/blob/dev/providers/opencode/models/<id-without-provider>.toml . All free offers may change. The public GET https://opencode.ai/inference/v1/models failed in the ChatGPT container (normal DNS resolution failed); the web tool also could not open the endpoint. No alternate resolver, mirror, provider account, API key, inference call, or auto-recharge was used. Actual catalog eligibility and strict no-charge behavior remain unverified. No ranking by measured coding quality: none of these models was benchmarked in this session. DeepSeek is the best first comparison because it is already pinned and had one earlier anonymous synthetic diagnostic; the others require new explicit price pins, live catalog and isolated no-credentials/no-paid-route verification before any public-data-only synthetic inference. Production remains offline.

## Next acceptance
When existing included compute and zero-dollar hard stop are verified, run only the three new native tests on the existing pinned WASI assets:
`PILOT_CODING_WASI_ROOT="$HOME/.agent-cloud-pilot-v11/wasi-v29" python3 .devcontainer/test_syntax_native.py`
Then if they pass, use a separate new synthetic coding workflow with fresh independent tests and capture the precise implementation/repair candidate and diagnostic. Do not reopen exhausted retries or alter previous task identities/history. Do not repeat the already-passed small live accept, infrastructure/restart tests or old suites without a concrete reason. If Qwen repeats errors despite the new diagnostic, stop and evaluate a separately verified free model rather than repeatedly consuming included compute. No need for new installation. No live success or production readiness claimed.
