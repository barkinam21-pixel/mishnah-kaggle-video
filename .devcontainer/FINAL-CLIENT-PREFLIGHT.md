# Official OpenCode client preflight — 2026-12-03

Base 08d93ef5b28ae796efecde2821bbf921305d08cd. Public catalog job 47123542647 / 144313659368 completed successfully: DNS true, HTTP 200, all four candidate IDs present. No repeat of that probe or earlier 15/13 tests.

New read-only official client check: GitHub release v1.19.6, published 2026-11-17, official linux-x64-baseline archive SHA256 8443113b3f3dfebf8b0fa91c4377e5519a62b9231732d9344a5df001e4a852b3. Source https://github.com/anomalyco/opencode/releases/tag/v1.19.6. The standard public runner checks live official models.opencode.ai/api.json prices, uses fresh per-test HOME/XDG and env -i, then launches only the models command inside a separate network namespace as a non-root user without credentials. Exact provider/model allowlists: all four, then DeepSeek alone. No checkout or execution of user code, no inference, no credentials, no provider fallback, no paid runner. All downloaded assets are temporary. This does not prove the client's online background calls are limited.

Source inspection at v1.19.6:
- packages/opencode/src/provider/provider.ts lines 221-242: anonymous provider removes models with nonzero INPUT price, uses public marker; this alone does not independently check output/cache costs.
- lines 1496-1503 and 1725-1754: V1 enabled_providers and provider whitelist are checked. Use these version-specific settings rather than assuming current V2 policy schema.
- packages/core/src/models-dev.ts lines 160-226: official metadata URL and offline file override; disable background metadata fetch.
- packages/console/app/src/routes/zen/util/handler.ts lines 103-119, 697-700, 834-838: public marker treated as no key, anonymous auth allowed only for permitted models in legacy handler; newer inference path may be selected, so source is NOT proof of deployed server behavior.
- Current official https://opencode.ai/docs/models/ and https://opencode.ai/docs/console/models/ describe free models and requirement to use OpenCode client. https://opencode.ai/docs/console/budgets/ documents zero budget for authenticated account spend, but no account setting was accessed.

Stop before live inference until actual official client preflight passes and the live anonymous route and account isolation/no-paid-route behavior can be justified. Offline allowlist alone is not a provider-side billing guarantee. No benchmark scores exist. No Work, Codex, M3, PC or Codespaces; standard public runner only. Production unchanged.

## First run and targeted correction
Run 47124183781, job 144315935368: official archive SHA256 verified; all four live metadata prices zero; exited 1 before catalog output. The shell's sysfs interface test may not reflect the current network namespace (the existing sysfs mount can show host interfaces). Exact failing predicate was not logged. Replace it with socket.if_nameindex() and a distinct /proc/self/ns/net identity check; both must pass under a non-root UID before launching the client. No isolation relaxation or live inference. A fresh ephemeral runner necessarily re-verifies downloads and prices.
