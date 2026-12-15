# Copilot live deployment of 6ce1720 · 2026-12-15 19:44 UTC

**DEPLOYED**: Commit `6ce172031e887ebfb076470d41e0e00d1a30d491` ("Add progress ledger, failure recovery and verify-on-stop") is now live in fluffy-disco Codespace, `~/.agent-cloud-pilot-v11/hermes-go-profile`.

**Status**: ✅ Running and responsive
- **Model**: deepseek-v4.1-flash (unchanged via OpenCode Go)
- **Port 8765**: Confirmed PRIVATE (gh codespace ports verification)
- **Process**: Running (PID 400), /ready = true, 30s uptime achieved (failure counter reset)
- **Database**: Backed up pre-deployment (`pilot-chat-before-6ce1720.sqlite`); 14 existing jobs preserved
- **New features**:
  - Progress ledger: last 8 actions/failures fed back each round for context
  - Failure recovery: strategy-specific remedies (read-before-edit, full rewrite on syntax error, change-approach on repeat)
  - Verify-on-stop: Hebrew disclosure if code edited but not executed; nudge to run WASI test when available
  - `pilot_learning` table created on first action (tracks mode/action success/failure for hints)
- **Budget**: Original $7 ceiling maintained (not new allocation)
- **Rollback**: `before-6ce1720.py` → `releases/7a7a381b/pilot_chat.py` (previous build)

**Verification**:
```
readlink ~/.agent-cloud-pilot-v11/hermes-go-profile/current-chat.py
# Output: releases/6ce1720/pilot_chat.py

curl http://127.0.0.1:8765/ready
# Output: true

gh codespace ports -c "$CODESPACE_NAME" --json sourcePort,visibility | grep 8765
# Output: private
```

**Deployment procedure**: Fetched remote branch, extracted pilot_chat.py from git, backed up database, verified no running jobs, created release symlink, started via pilot-start.sh with proper Codespace name and OPENCODE_GO_API_KEY guards. Existing jobs remain accessible. No model, auth, or M3 changes.

**Known limitations**: `pilot_learning` table created lazily on first action (not pre-migrated); new features offline-validated only (live DeepSeek streaming/cancel testing pending); rollback ready if issues arise.

---

# Adaptive delivery and recovery · 2026-12-15

Current source f16eab7dcaa00084653061e3b14fd63e600bbc72. Tests through 48fd181f6e28e8b6e332cae06844ba71e8fa53ce. Earlier release notes below are historical.

## Copilot continuation · 2026-12-15

- Commit `b7c97d8f98c2417a85ec5154b63206db0e9faee5` continued from PR #35 head `d6b076ecad0d9f9deffac9ef649f8366b2752c26`; it changed only `.devcontainer/pilot-start.sh` and its fixture.
- `gh codespace ports` is now bounded to 14 seconds per attempt. A private-port result plus a successful command exit is still required before the selected chat starts; timeout, malformed JSON, missing visibility and a public port all fail closed.
- The selected chat remains protected by one `chat.lock`, but a crash is now relaunched up to three consecutive startup failures. A process that stayed up for 30 seconds resets the rapid-failure count. Explicit HUP/INT/TERM stops are not retried.
- The chat runs in its own `setsid` process group. The guard terminates and reaps the chat and any remaining worker descendants before exit or restart, preserving the existing selected-database path and queue state.
- Offline regressions passed: `cd .devcontainer && bash -n pilot-start.sh test_pilot_boot.sh && bash test_pilot_boot.sh`; the fixture covers private/public/failed/stalled GitHub CLI, outer timeout, duplicate lock, supervisor stop during port wait, descendant cleanup, intentional stop and three-failure cap. Existing `test_pilot_reconnect.py`, `test_pilot_entry.py` and `node test_pilot_launch.cjs` also passed without model calls.
- With temporary isolated `python-pptx`, `python-docx` and `openpyxl` test dependencies, `test_pilot_delivery.py`, `test_pilot_adaptive.py`, `test_pilot_reasoning.py` and `test_pilot_recovery.py` all passed. Without those dependencies the Office paths intentionally pause before a model/tool call; this is a fail-closed dependency gate, not a successful delivery. The temporary dependency target was removed.
- `test_pilot_speed.py` passed; its current local fixture reported 0.97 ms mean for ten conditional loopback `/jobs` GETs and 3,539 bytes gzip versus 210,744 bytes plain. This measures only local HTTP cache behavior, not dispatch, model, browser or real-device latency. `test_pilot_join.py` remained unexecuted because Playwright is absent in this checkout; the previously recorded isolated Chromium run is not repeated or superseded.
- This continuation was not installed or tested in the real `fluffy-disco` Codespace, did not inspect billing, did not change its private-port setting, and made no provider/model request. It is not evidence of authenticated real-device cold wake. The active selected release remains the previously recorded f16eab7d build until an idle, quiescent, zero-budget-verified promotion selects this commit.
- Exact next gate: in the existing authorized Codespace only, recheck the $0 stop budget, remaining quota, private 8765 and live queue backup; switch `current-chat.py` with the documented quiescent procedure; verify `/ready`, one real stop/start from a fully stopped Codespace, foreground phone wake, existing-chat resume and intentional rollback. Then continue with measured streaming/cancellation and source-provenance work; do not expand provider, billing, permissions or M3 scope.

## Copilot continuation II · intelligence, streaming and isolation

- Commit `82004a105addcab54b89eed8870715b4ef9d959f` continues directly from `42acb33fd41c22050f52ecd5e366b5e3e97a93c9` in PR #35. No provider, model, billing setting, Codespace, selected live release or M3 state was changed.
- Existing action progress is now pushed through bounded `pilot_events` records and an authenticated same-origin SSE `/events` endpoint. The browser falls back to its existing `/jobs` polling when streaming closes or is unavailable. This is real server-push progress, not provider token streaming; the installed synchronous Hermes `run_conversation` interface still returns a final response.
- Worker launch is now monitored with `Popen`, a dedicated process group and capped stdout/stderr pipes. A pause is observed at most 200 ms later, terminates the worker group, and preserves the paused SQLite row. Server TERM/HUP shutdown kills registered groups, including descendants left after the leader exits; a normal worker exit also clears surviving descendants. No force-stop was applied to a real task.
- `/review` still uses exactly two model calls, but the two isolated leaf reviewers now run concurrently. A failure from either remains a hard review failure; there is no recursive agent, no extra tool access and no paid fallback.
- Durable `pilot_learning` rows contain only intent/action success and failure counts. The prompt may receive one weak hint only after at least three outcomes for that action; raw prompts, replies, files and user memory never enter this table. Invalid or unseen actions aggregate as `answer`.
- The constrained JSON tool interface now offers an optional `test` action when `PILOT_CODING_WASI_ROOT` is explicitly present. It reuses the existing pinned `coding_wasi_host.py`, strips the model key from the runner environment, accepts only bounded text projects, and publishes a new immutable ZIP with selected artifacts. There is no fallback to unrestricted subprocess execution, shell, network access or a different sandbox. A missing archive, wrong checksum or WASI failure blocks the action.
- New focused tests are `test_pilot_streaming.py` (five cases: SSE, paused worker descendants, server shutdown, fast oversized output, orphan after leader exit) and `test_pilot_intelligence.py` (three cases: parallel reviewers, aggregate learning bounds, clean WASI wrapper contract). All passed, including `ResourceWarning` treated as an error for streaming/lifecycle tests. A read-only code review found no remaining high-confidence issue in this diff.
- Affected existing regressions passed with temporary isolated test-only dependencies: delivery, adaptive pairing, reasoning, recovery and the full non-browser media/lab fixtures. The five media formats in the lab checked successfully with the existing optional encoder path. Entry, reconnect, foreground launch and speed fixtures also passed. The latest local cache run measured 0.52 ms mean for ten conditional loopback `/jobs` reads and 3,540 gzip bytes versus 210,744 plain bytes; this is not model, browser or real-device latency.
- `test_pilot_join.py`/the Playwright browser suite was not run because Chromium/Playwright remains absent in this checkout. The real pinned WASI archives are also absent, so the wrapper was validated with a protocol fixture only; the separately documented WASI host acceptance remains the relevant prior evidence, not a new live claim. Official Hermes web documentation could not be fetched in this environment, so no unsupported native delegation or SDK streaming behavior was enabled.
- Exact next development gate: add provider-token streaming only after verifying the installed Hermes/OpenCode adapter exposes a cancellable stream without changing the model or auth; otherwise retain SSE progress. Next, run the optional WASI action once against the existing pinned private archives with a synthetic project, then add a semantic self-check before publication only if it fits the two-reviewer call budget. Live acceptance still requires the existing authorized Codespace checks, private queue backup, complete stop/start, Android/Windows PWA wake, and rollback. Keep the active release, M3, quota and billing unchanged until Work/ChatGPT performs that deployment gate.

## Copilot continuation III · answer streaming and semantic quality

- Commit `1780b28a7ca7992f0753370393df6c0592b7a948` continues directly from `11a1e9c9ed7eb2ef06551481a8f2c31c07b4dd86`. No provider, key, model, billing, selected release, Codespace or M3 change was made.
- The pinned Hermes source `1c995639c17da957365945abb9967d30c7cc0cca` was checked directly (`run_agent.py` / `agent/turn_facade.py` / `agent/stream_delivery.py`). It exposes `run_conversation(..., stream_callback=...)`, where the callback receives visible text deltas. The pilot now uses that exact interface for direct textual answers only. Structured tool JSON, `/research`, `/review`, file actions and code actions are not streamed as apparent success; they remain behind the existing validation/action boundary.
- Real reply text is bridged through the existing private SQLite/SSE path. New `pilot_streams` snapshots retain at most 12,000 characters per active job; reconnect starts from one atomic snapshot/cursor and visibly labels a truncated prefix. The worker's final verified SQLite reply remains the durable result. This requires no second model client and adds no model call.
- Semantic recall now combines existing bilingual concept groups with Hebrew/English normalization, diacritic removal, conservative stem variants, exact identifier preference and cached trigram similarity. Fuzzy work is capped at 24 prompt terms × 48 terms per candidate; exact matching remains uncapped. Public `/research` and reviewer prompts still receive no private history/notes.
- Fixed offline A/B evaluation `test_pilot_semantics.py` improved top-1 retrieval from **0/7** lexical baseline to **7/7** on recall, RTL/accessibility, cancellation, parallel review, Hebrew typo, WASI isolation and provenance paraphrases. Twenty repeated rankings over 243 stored items measured **1.244–1.525 ms** (mean **1.339 ms**). These are curated routing/retrieval metrics, not a model benchmark.
- `test_pilot_streaming.py` now covers eight cases, including the supported adapter callback, hidden structured actions, 12 KB snapshot replay, stale cursor, cancellation, shutdown and orphan cleanup. A `ResourceWarning`-strict run passed. Existing delivery/adaptive/reasoning/recovery/evidence regressions passed with the same isolated test-only Office dependencies.
- Research output now discloses a single independent-source risk when applicable. GitHub web, raw and API URLs normalize to `owner/repo`, including `.git` clone URLs, so two paths through one repository do not count as independent evidence. The provider's source URL allowlist and no-snippet citation rule remain unchanged.
- Added a compact creative intent with a concrete-coherence/self-check route, without an additional model call or longer generic instruction. Tool availability and selection stay bounded by the existing JSON action schema and WASI/Office gates.
- Open-source memory research: `mnemosyne-oss/mnemosyne` is MIT and SQLite-based, but its useful local vector profile is documented around 800 MB, while core/API vectorization can send memory/query text to an embedding endpoint. It was not installed or connected: the current bounded in-process recall avoids a new dependency, RAM jump, remote-memory disclosure and a competing database. Re-evaluate only if local embeddings fit the live Codespace and all source/dependency/billing/privacy gates are independently approved.
- Official Hermes browser documentation remained unreachable from this environment, but the exact pinned public source was sufficient to verify the callback. No live provider stream, first-token latency, real adapter cancellation, model quality or device rendering was tested. Keep the installed synchronous action fallback until a synthetic live direct-answer check confirms visible deltas and stop behavior.
- Exact next development gate: Work may select this commit only after the existing `$0` budget/private-port/queue-backup procedure. Then run one synthetic Hebrew direct answer and one file/request action: verify the first visible delta, no raw JSON leakage, page reload snapshot, pause under 1 second, final SQLite reply equality and rollback. Do not repeat the 0/7→7/7 retrieval suite or the fixed streaming fixture. Next coding work can focus on bounded cross-session semantic aliases and semantic self-checks from independent tool evidence, not provider guesses. Keep M3 and the active release untouched.

## Copilot continuation IV · budgeted routing upgrade (from `654fee1`)

Budget: ceiling $7, deliberately a small slice. No quota meter is reachable, so consumption is **not verified**; conservative estimate is well under $2 (no web research, one local session, no subagent reviews, no model calls).

Change: `intent()` was a first-match regex, so one stray word overrode the real task (`תכנת` inside "מתכנתים" routed a joke to code; `למה` beat math; `מהו`, `כמה זה`, `נגזרת`, "weigh", "what is" fell through to `direct`). It is now weighted evidence (`INTENT_SIGNALS`) with a negation filter (`אל תסביר`) and the old priority as tie-break. Still no extra inference; worst case on 50k-char hostile input ≈ 80 ms, typical <1 ms. Depth guidance, learning hints and `streamable_reply` consume the better label unchanged.

Evidence (routing accuracy only — not a model-quality benchmark):
- Set A (40 mixed Hebrew/English) 25/40 → 40/40; set B (30) 12/30 → 30/30. Both were inspected while fixing, so they are tuned.
- Set C (36) was written blind before the new router: old regex 20/36 (56%), first scored router 29/36 (81%). Patterns were then generalized to the 7 misses, so C is now a regression set. The honest generalization estimate is ~81% on unseen phrasing.
- Gold labels were my own judgement; some are debatable (e.g. code-vs-compare ties). Streaming-gate labels were not tuned.

Tests: `test_pilot_routing` (3) new; streaming 8, semantics 3, intelligence 3 pass. With temporary Office deps adaptive 6, recovery, delivery and `pilot_quality.py` (7) pass; deps removed afterwards.

Not verified: live model quality or latency, real adapter streaming/cancel, browser suite, WASI archives, live deployment, real quota use. Evaluated but not done: any extra model calls (planner/critic) — no evidence they help DeepSeek here.

Continuation: (1) Work/ChatGPT run the live gate listed above (private port, $0 budget, Hebrew direct answer streams, file action pause <1 s, rollback). (2) Next model: review real misrouted prompts (local `pilot_learning` outcomes) before extending routing; try a held-out *answer-quality* eval with the live model (needs quota decision); consider letting `streamable_reply` stream `creative`/`explain` requests that contain "כתוב" but no file noun.

## Copilot continuation V · autonomous loop: ledger, recovery and verify-on-stop (from `7bd54b4`)

Budget: ceiling $7; no quota meter is reachable, so use is **not verified**. Conservative estimate: well under $2 (one local session, one read-only review, no model calls, three small source reads from the pinned Hermes tree).

Research: pinned official Hermes (`1c995639`) ships `agent/verification_stop.py` (edit → require fresh verification evidence before finishing, bounded nudges, honest "ad-hoc, not suite green" wording), `repetition_guard.py`, `tool_guardrails.py`, `plan_prompt.py`. Our loop deliberately disables native tool dispatch, so none of these ran. This round ports the policy of the first into our own bounded loop; the rest stay unused (no evidence yet that they help; native `todo`/delegation remain off by rule).

Changes in `execute_request` (one architectural change, no new component):
- **Progress ledger**: every action and failure is recorded and the last 8 are fed back each round, so the model reasons over what already worked or failed instead of only the last result.
- **Strategy change on failure**: failure-specific remedies (read with `find` before an exact-match edit, rewrite whole file after a syntax/JSON error, "change approach" if the same failure repeats). Complex non-render work (cap 6) tolerates 4 failures instead of 2; other flows unchanged.
- **Duplicate action**: first repeat returns the earlier result and redirects the model instead of aborting; a second repeat still stops. Results of read/inspect/test are invalidated by any later write/edit/project so stale output is never served (review finding).
- **Verify-on-stop**: if code files (`CODE_SUFFIX`) were written/edited and never executed, the final reply gets an explicit Hebrew disclosure (deterministic, no extra call). Only when `PILOT_CODING_WASI_ROOT` is set, a project ZIP exists and a step remains, one nudge asks the model to run the isolated `test` action first. Prose, media and research flows are untouched.

Evaluation (`test_pilot_autonomy.py`, scripted fallible model; measures orchestration, **not** model intelligence): scenarios were written before the change; checker bugs (final-ץ regex, versioned filenames) were fixed after the first run, identically for both loops.
- Old loop 5/9 on the first 9 scenarios (0/4 recovery/honesty, 5/5 cost and termination guards); new loop 9/9. Two scenarios added after the review (nudge path, stale-cache) pass 11/11 and are regression-only.
- Guards confirm no extra model call for prose, plain answers or already-tested code, and bounded calls (≤7) for endless or failing scripts.

Tests passed: autonomy 11, adaptive 6, streaming 8, intelligence 3, semantics 3, routing 3, recovery, delivery, `pilot_quality.py` (7, with temporary Office deps, removed). `test_pilot_controls` needs Playwright (absent; same before the change).

Not verified: real DeepSeek behaviour under the ledger/remedy text (could help or add noise), the nudge with real WASI archives, live streaming/cancel, live deployment, real quota use. Disclosure wording is Hebrew only.

Continuation: Work/ChatGPT run the live gate listed earlier plus one live prompt where the first edit fails, to confirm the progress text helps rather than confuses. Next model: if real transcripts show gains, consider an explicit optional `plan` step (Hermes `todo` semantics) only for cap-6 requests, and measure it against this scenario suite first.

## Operational status

- Live current-chat.py points to releases/f16eab7d/pilot_chat.py (blob 7203eacd91e0a590a4e3d9fbc93eb54b633e3705). Private 8765 verified and SQLite backed up before switching. Rollback links before-f16eab7d.py, before-9d0a26c2.py and before-7898692a.py retain successive previous releases. Keep the releases including optional dependency targets. Use the idle-only switch procedure below. Do not restore an old DB over newer history.
- 7898692a introduced additive pilot_resume and pilot_outputs tables. For newly recognized media jobs the worker reserves a filename and SHA-256 before atomic publication. Explicit resume is idempotent per parent, limited to that conversation, and skips validated formats. A missing artifact can be regenerated. A changed one halts recovery. No automatic side effects, legacy backfill or arbitrary code replay. Test with test_pilot_recovery.py. No forced interruption of real user jobs. Local Qt WebEngine verified memory edit and resume button, live memory controls opened without changing personal notes. Memory shows the most recent 250 revisions. Disable and restore keep data.
- Research citations now accept structured URL fields with source-specific hosts. No free-text snippet or code-body scraping for citations. Tested with fixtures, no claim of factual verification. Use explicit /research for public queries only.
- Adaptive routing on 9d0a26c2 and f16eab7d uses bilingual lexical groups and follow-up context, targeted comparison, explanation, coding, math and planning guidance, short context for simple requests, and local exact percentage calculations. In a fresh directory guide character lengths on three examples went from 1298/1314/1291 to 621/658/599. This is not API token billing or end-to-end latency.
- One live Hebrew request for a Word introduction and Excel stages table on star formation revealed A1:B9 with unwanted document content in the sequential version. f16eab7d used one paired model round for both outputs, seen in the authenticated web UI within about 27 seconds. Reopened both, checked SHA-256 and structure. Four Word paragraphs (two heading/body pairs), A1:B4 with one header and three data rows. The displayed metric counts application calls to run_conversation, not provider retries. No baseline wall-clock comparison. Test via test_pilot_adaptive.py. No new installs or provider changes.
- Remaining priorities include robust semantic and factual checks beyond counts, independent real-device cold wake, cross-chat semantic indexing with opt-in boundaries, isolated code execution, secure delegation, streaming and multimodal generation. Do not extend spending, tool privileges or automated background activity. Billing settings and remaining provider quota were not independently rechecked.

# Private pilot delivery · 2026-12-15

PR 35, branch `hermes-lab-ad71824`. The checkout in fluffy-disco belongs to another branch with local changes. Do not pull or switch that checkout. Only selected files were staged in the private profile, never the original installation. No keys, conversations or database copies belong in Git.

## Live evidence

- Starting chat build babfb019. Synced private-port failure handling from the separate safe-boot branch into the PR. This does not replace the already-installed startup script or rebuild the Codespace.
- a66c8bd6 ran a new Hebrew presentation request through the private web form. The agent authored the content, the application chose PowerPoint and saved light.pptx. A separate python-pptx read returned 3 slides, 31,314 bytes, ZIP test returned no errors. Download control observed within 55 seconds of send including browser polling. No manual rendering or repeated inference for the check.
- Final chat source 5f038b5f, blob b4223968a3073694df3baa30f0e8bfd12dae589a. Live /home, install URL and attachment picker observed after switching. No second paid inference test. GitHub authentication stripped #home in the earlier test. /home is a request path and the manifest and offline worker now use it. Cold authentication and device installation remain unverified.
- Private visibility checked before switching. Loopback only. Quiescent switch with SQLite backup, no migration. Active profile under ~/.agent-cloud-pilot-v11/hermes-go-profile, current-chat.py points at releases/5f038b5f/pilot_chat.py. before-5f038b5f.py points at the prior a66c8bd6 build. Keep f9d46d00 and its optional dependencies, which are reused by symlink. Backups before.sqlite live inside private release directories. Never restore the database to revert code. For rollback recheck port and queue, take a fresh SQLite backup, acquire an immediate transaction, check no queued/running jobs, terminate only the verified current-chat.py PID, atomically restore the previous script link, await chat.lock, launch pilot-autostart.sh and check /ready. Preserve user work and paused jobs.

## Scope and checks

- test_pilot_delivery.py, test_pilot_entry.py, pilot_quality.py passed in isolated local fixtures. Run from this directory with Python and the Office dependencies. 20/20 curated routing examples in the latter are a regression set, not a model benchmark. In three matched fake PowerPoint outputs (prose only, valid page JSON, fake text write), babfb019 returned two false successes, the new path zero and one valid deck. The deterministic renderer saves a model round trip for a successful single-format request. Heuristics can still misclassify ambiguous or mixed requests and do not verify the truth or quality of authored text.
- Qt WebEngine loopback at 360 and 1280 widths verified prefill, one valid download with a missing file suppressed and running to paused. Playwright browser binary was absent locally. test_pilot_controls.py is the portable Playwright equivalent, not a CI pass. Local arithmetic median 0.19 ms over 21 SQLite work calls excluding dispatch, network and browser. No end-to-end speedup estimate.
- UTF-8 attachment acceptance, CSRF rejection, unsafe names, token-like text and wrong-type rejection tested locally. Up to 32,000 bytes, simple filenames, renamed .txt, excerpted to 7,500 characters plus marker. Secret filtering is heuristic. Never upload credentials. One attachment per regular draft. No binary or image ingestion. History and memory are private and persistent. /forget ID disables a note without deleting it. /restore ID creates an active copy.
- Adaptive outer action caps 2/4/6 plus final response. One corrective attempt. Two concurrent chats max. Pause is cooperative between calls, never a guarantee that in-flight work was canceled. Resume prepares an editable request. Existing files persist. No automated re-run of interrupted writes. /review still uses two serial isolated reviewer processes. Public /research receives no chat notes/history and uses only allowlisted sources. Crossref is metadata only, tested with a fixture. Returned links do not prove claims.

## Compatibility and gates

Installed source inventory included delegate_task, browser, memory, session_search, skills, vision, web, MCP, cronjob and todo. Delegation code reads depth and concurrency settings. Official reference https://hermesagent.com/docs/user-guide/features/delegation describes inherited tool access. Do not enable broad native dispatch. Keep native delegation, execution, browser, automatic skill updates, timers, plugins and unrestricted Git disabled until tested with isolated permissions, no secrets, no paid fallback and bounded calls. The current app uses constrained JSON actions, scoped MCP, local lexical retrieval, syntax checks and ZIP maps. It is not an execution sandbox. No new inference providers. Hermes and python-pptx upstream MIT license files reviewed. Existing tools retained. No new runtime installations.

Next priorities are staged evaluation of least-privilege delegation, source provenance beyond URL matching, richer mixed deliverable/edit requests, safe code isolation, streaming with cancellation, and real-device cold wake. No generative media backend, image understanding, semantic embeddings or automatic production self-modification was enabled. Recheck account quota and billing controls before expanding usage. Do not touch M3.
