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

## Observed official client success
Run 47124323439 / job 144316434220 completed successfully at b8cf5cdd. The official archive matched SHA256; all four current metadata prices were zero. Both fresh non-root profiles had distinct network namespaces with only lo, and the real official client listed exactly four candidates, then exactly one DeepSeek candidate. See https://github.com/barkinam21-pixel/mishnah-kaggle-video/actions/runs/47124323439/job/144316434220 . No inference requests. Source inspection of packages/console/app/src/lib/inference-proxy.ts at v1.19.6 shows forwarding strips auth headers for keyless anonymous requests, but does not establish the live gateway's internal billing policy.

New routing fixture uses the same official pinned binary, one model per profile, fixed session title, explicit small/title/summary/compaction model, disabled project config and tools, 1024 output cap, no credentials, separate loopback-only network namespace. The synthetic HTTP server never forwards. It rejects any request beyond the first, wrong model/route, tools, account auth, or missing/excess cap; it returns only a scripted ROUTE_OK SSE. A pass is real client protocol behavior against a mock, not live model quality or a verified provider-side billing cap. No external inference permitted by this revision.


## Anonymous billing review and benchmark gate — 2026-12-03

Reviewed PR #33 at c549f7d. The existing four-model client routing results were accepted without rerunning them. OpenCode's official model table lists DeepSeek V4.1 Flash Free, Flint 40B Free, MiMo V2.6 Flash Free and Nemotron 3.5 Lightning Free at zero input/output price. Its product page describes account-free access to free models. The public model list also contains paid models, so visibility there does not prove anonymous inference eligibility. The official inference docs require credentials for paid models and restrict free-tier chat to OpenCode clients. The pinned v1.19.6 proxy treats `public` as a marker, skips account lookup for anonymous requests, and removes API authentication headers on forwarding. The proxy delegates authentication and accounting to the destination. The successful loopback test does not exercise that destination, and the published documents do not establish the live anonymous eligibility of each exact alias. Nemotron access also carries NVIDIA trial terms, and Flint can retain content for 30 days.

Sources: https://opencode.ai/ , https://opencode.ai/docs/console/models/ , https://opencode.ai/docs/console/api/models/ , https://opencode.ai/docs/console/api/inference/ , https://github.com/anomalyco/opencode/blob/v1.19.6/packages/console/app/src/lib/inference-proxy.ts .

The complete four-way comparison remains gated on confirmation of the exact zero-cost anonymous inference route and any required trial consent. No inference or paid-model probe was sent, no winner was selected, and no new Hermes provider was enabled.

For the comparison, use one credential-free isolated official client profile per model, with the exact model allowlisted, a single allowed request destination, no redirects, and the same token/time limits. Give all models the same synthetic coding task and the same deliberately defective starter for the repair task. Score syntax, independent hidden WASI cases, exact output, and repair success. Keep transport/rate-limit failures separate from coding failures. Record model ID, finish reason, timing, and artifact hashes. Use only synthetic data. For a winning model, validate any supported official-client adapter first against a temporary Hermes queue with an explicitly allowlisted synthetic memory note. Keep user memory, private files, and production queues outside the external route. Direct free-tier requests from Hermes are not a supported substitute for the OpenCode client.


## Single live DeepSeek attempt — 2026-12-03

Commit f8449f6 added a one-shot public standard-runner workflow. [Run 47175444213](https://github.com/barkinam21-pixel/mishnah-kaggle-video/actions/runs/47175444213/job/144499902373) verified the pinned OpenCode v1.19.6 archive and the exact DeepSeek Free zero-price entry before starting the official CLI. The process used a fresh HOME/XDG, a sanitized environment, only the exact provider and model, disabled tools, and no account, API key, paid fallback or payment method. The task was a synthetic CSV normalization program. The workflow prepared three independent WASI cases.

The CLI exceeded the 75-second deadline. The runner log confirms the client was launched but contains no provider result, HTTP status or reported cost. It does not establish whether inference reached the gateway. No verified source was produced, WASI acceptance was not reached and Hermes remained on its existing route. The workflow does not run on manual reruns of the same attempt. No catalog or mock routing suite was rerun.

For any newly authorized attempt, the missing diagnostic is client progress from the ordinary official route: collect narrowly scoped client status on timeout, without printing credentials or enabling a provider fallback. Keep distinct outcomes for route failure and code rejection.
