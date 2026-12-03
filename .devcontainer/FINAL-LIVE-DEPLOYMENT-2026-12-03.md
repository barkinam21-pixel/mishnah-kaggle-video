# Final observed state — 2026-12-03, after real stop/start

**NOT READY for final autonomous phone acceptance.** The genuine small Hermes→local Qwen→WASI accept trial passed, but both required CSV tasks failed final independent checks. No failed task was manually marked passed, no retry cap was cleared, and earlier model-passing stages are explicitly historical.

The existing Codespace was actually stopped and started again: the kernel boot ID changed. All seven queue/history/memory table snapshots matched exactly; their canonical digest remained `f7f0f1aee95c884d7fe7495cf0c6bb368c8839a825872564a2699c1e6ecb764a`. All stored artifact bytes/SHA256 and existing installation file size/mtime metadata matched, and the pinned Hermes Git commit remained unchanged. This proves persistence of the observed **failed** task states, not recovery of successfully completed complex tasks.

The original `0d317420e2bb474e8f93360a5c497bbb` has 23 history entries and final phase **failed**. The constrained JSON plan fix passed a real Hermes/Qwen trial (83 completion tokens). The subsequent missing-io execution error entered actual model repair; repaired code executed and the model approved it, but independent exact acceptance rejected the summary's missing terminal newline. Further real fresh WASI revalidation found a substantive no-valid-number error too: input becomes a newline and summary uses None for extrema. Quote/plus-signed normal cases produced the correct sorted values, but this is not full acceptance.

Workflow `30c35a51d4064905bd7c066383394c4d` is **failed**. Its replacement final child `3aa1c11b0dc54a2695db8f3ccad02de9` twice used `csv.reader([text])`; fresh multi-line input failed even though normalized initial input and the model verdict passed. Its one-retry boundary remains intact. Synthetic memory `final-live/csv_summary` revision 1 and the exact snapshot persisted.

The private dashboard was restarted after the whole-Codespace restart as PID1320, listening only on 127.0.0.1:8765. Official gh reports the forwarded port private. Its session password rotated and remains only in /home/node/final-phone-private.log. The empty queue does not reload the model. This is a running private dashboard, **not** a claim that phone visual interaction or general autonomous coding acceptance passed. The cloud-browser private app origin restriction was not bypassed or retried.

Final signed-in GitHub billing UI: Codespaces consumed $1.85, discounts $1.85, billable $0; zero-dollar Codespaces budget still says Usage blocked. Account month-to-date figures may lag. No purchase, new paid AI route, M3 operation, personal-machine operation, or Hermes/Qwen reinstall was performed. One anonymous OpenCode synthetic diagnostic passed the existing exact zero-price metadata/catalog checks; it did not receive private data or replace the offline production route.

Raw synthetic task histories, prior artifacts, genuine accept sources, SHA256 receipts, independent observations and real-restart evidence are committed under [evidence/final-live-2026-12-03](evidence/final-live-2026-12-03/README.md), evidence commit `c4ac0a8422a8865eee87f7525f658af871ee3884`.

Next work is substantive coding-agent repair reliability, not installation: preserve the current IDs/history and failed evidence; address repeated faulty CSV generation, faithful use of exception feedback, empty-result handling and exact output formatting under the existing bounds. Do not clear retry counters or weaken acceptance/isolation to get a green state. Retest targeted live compatibility only; do not repeat the passed small accept or the old nine regressions without a new reason. Actual phone UI acceptance remains outstanding. No always-on free host or keep-alive bypass was introduced.

---

# Final live deployment — 2026-12-03

## Real acceptance passed

Started from PR #33 head c7041733cd054adc00c8dd606e85f5d66c56db56 in the existing Codespace fluffy-disco-xr9x5v466q99h9qw. Reused pinned Hermes, Qwen/llama archives and the two existing WASI archives. No M3 or personal-machine command, external AI provider, payment or old regression-suite rerun.

The actual documented `accept` command eventually printed:

```
V29_CATALOG_PROBE wrong_key_http_401_authorization
V29_CATALOG_PROBE valid_key_http_200_other_response
MODEL_CONTEXT 8192 requested 8192 cache f16
V29_NETWORK_GATE bounded-guard
V27_TASK_TERMINAL ab3cd28954bd432e81bb4cb165ddabe0 passed
HERMES_WASI_INDEPENDENT_ACCEPTANCE_PASS
```

This was real pinned Hermes inference against local authenticated Qwen and actual WASI execution, not a scripted planner. The synthetic workflow used the same worker and independent-case checker. Its receipt was `kind=user_cases_v1`, count 2, cases_sha256 `e12a91b820f8132eecbf33597073bf3b389856ff27a6b22c7b4a58963dfc969d`. The unchanged fixture cases are in the documented accept command. Code and verification were not manually substituted.

Independent host reads matched every published SHA256:

| Artifact | SHA256 |
| --- | --- |
| input.txt | 787ec76dcafd20c1908eb0936a12f91edd105ab5cd7ecc2b1ae2032648345dff |
| main.py | d96984d6f43f4f76659d73c20e4b6cfcbf1e04c52783ea0e8a4360157175f3cd |
| note.txt | 8a8de823d5ed3e12746a62ef169bcf372be0ca44f0a1236abc35df05d96928e1 |

The final live implementation used 121 completion tokens with cap 1024; verification used 63 with cap 512. Both reported finish_reason=stop. No truncation was observed in that passing trial. Earlier live evidence still shows that larger tasks can hit caps; this passing small trial does not establish unrestricted coding capability.

## Live failures investigated and fixed in this PR

- `gh` was absent. Debian's 2.23.0 installed successfully but its Codespaces port check hung while the ordinary GitHub API worked. Official gh 2.106.0 was fetched from cli/cli, verified against its release checksum and installed at /usr/local/bin/gh. It returned sourcePort 8765, visibility private. Hermes/Qwen were not reinstalled.
- The first real candidate wrote output.txt instead of updating input.txt. Independent acceptance rejected it despite the model's positive verdict. The planner now explicitly receives the in-place phone contract and fresh-input requirement; hidden cases remain excluded from prompts.
- A later real plan split one text conversion into four unnecessary steps. The planner now keeps one transformation within one implementation/validation step. The accept goal explicitly requests one step without changing its cases.
- A correct initial-output implementation was rejected for false model citations. Verifier response grammar now offers only exact file/snippet pairs derived from the supplied artifacts. The existing semantic verdict requirement, host citation validation and independent cases remain mandatory. This does not make citations proof of general correctness.
- Acceptance now preserves its synthetic queue, history and artifacts under the private `hermes-v27/acceptance-evidence/` directory on success or failure. It does not copy model keys or profiles.

Focused non-model checks performed for these changes: the one-shot isolated-queue test and new test_live_citations.py passed; py_compile passed for the first prompt change. No old nine-test suite rerun. The final real acceptance is the integration evidence for the changes.

## Budget checked before startup

GitHub budgets showed Codespaces $0.00 / $0.00, Usage blocked; other Actions/LFS/Packages zero budgets were also blocked. Separate All AI Credit SKUs $8 budget was not used or changed. Codespaces overview showed consumed $1.40, discounts $1.40, billable $0. Included usage displayed 120 core hours / approximately $10.80 allowance with $1.36 applied and 15 GB storage / approximately $1.05 allowance with $0.04 applied. These are inspection-time UI figures and can lag. No additional invoice or paid inference was initiated. The zero Codespaces budget is the financial boundary.

## Existing queue and phone service

A full SQLite backup was saved privately under mobile-v27/private-queue-archive/pre-final-*.sqlite3. The original task 0d317420e2bb474e8f93360a5c497bbb and its history were retained. After starting the real service, recovery resumed it: last inspected state was planned, with seven history entries, while the real model was implementing its CSV program. No final outcome for this task was observed in this round.

The supervisor was started as PID 15559, with local private log `/home/node/final-serve-private.log`. The ephemeral dashboard password is in that private terminal log and MUST NOT be committed or copied into this public report. The service was configured with the explicit pinned WASI archive directory and zero/private attestations after independent checks.

Real HTTP requests against the actual dashboard handler, before the subsequent browser restriction, returned 401 without credentials and 200 with its current session credentials for /workflow. Real form submissions using the served CSRF/nonce values returned 303 for /memory and /workflow. No credentials are included here.

New workflow: 30c35a51d4064905bd7c066383394c4d. Last inspected state queued. Its goal requests two distinct deliverables: parser.py for signed integer CSV parsing/deduplication/sorting, then main.py importing that parser and writing the normalized input and `count=N;sum_squares=S` summary. Scope final-live, synthetic memory key csv_summary, revision 1, was snapshotted in its context. The three independently selected operator cases include malformed fields, negative/plus-signed values, quoted values and duplicates:

- `3,-2,3,bad` + newline + `+7,0` -> `-2,0,3,7`; `count=4;sum_squares=62`.
- `"11",5,11` + newline + `-3,nope` -> `-3,5,11`; `count=3;sum_squares=155`.
- `0,0,+1, -1` + newline + `bad` -> `-1,0,1`; `count=3;sum_squares=2`.

These cases were authored by the deployment operator for this synthetic acceptance, not typed by the user and not generated by the tested local model. `user_cases_v1` is the existing receipt format name. No final workflow completion, repair success or result hash has yet been observed.

## Exact blocker and next actions

The cloud browser policy rejected opening the private app.github.dev dashboard. No alternate browser or local-device route was used. Subsequent automatic approval review ALSO rejected a read-only status command in the already-authorized Codespace terminal at fluffy-disco-xr9x5v466q99h9qw.github.dev, classifying it as an alternate-origin attempt after that dashboard denial. The denied status command was not executed. We did not bypass this restriction through a CLI, another browser surface, raw protocol or the user's personal machine.

Therefore the current background process/task states after the last observations are unknown. Do not infer that the original CSV task or the new multi-step workflow passed, that the phone page rendered successfully, or that a stop/start recovery test passed. No post-success real shutdown/restart was performed in this round. The last known service state was running under a zero-dollar blocked Codespaces budget.

Continuation requires restored authority for the existing Codespace terminal and, separately, user review of the private phone page if its cloud-browser origin remains disallowed. Then inspect the existing service before starting anything; read logs while redacting the password; independently validate original CSV output and fresh inputs; inspect workflow 30c35a51d4064905bd7c066383394c4d and its three-case receipt; record all hashes; perform actual Codespace stop/start and compare task IDs, histories, notes and hashes; restart the private service and verify credential rotation. Do not reinstall Hermes/Qwen, alter M3, enable a paid provider, rerun old suites unnecessarily, mark tasks passed manually or repeat accept now that its real success is established.


## Continuation after explicit terminal authorization

The user explicitly reauthorized the existing Codespace terminal. Direct terminal access succeeded; the private dashboard browser origin was not retried or bypassed. Codespaces remained zero-budget Usage blocked. A later UI read showed included Codespaces compute discount $1.67 of approximately $10.80 / 120 core hours and storage $0.05 of approximately $1.05 / 15 GB. Figures can lag. Port 8765 was rechecked through official gh and is private.

The original task reached passed with its eight-entry history preserved. The new workflow completed three real Hermes/Qwen/WASI children: 85ec3c601b814c4584cf3fccbd390ba0, 0ad9a1ff30144147ac45849a765934eb and 653805ceeeda4bdca6739682f74e26bd. It preserved the selected csv_summary revision-1 memory snapshot, returned input -1,2,3,4 and note count=4;sum_squares=30, and passed its three initial independent cases. This completion was NOT sufficient for final acceptance: the quoted-value case redundantly included the same value unquoted, masking missing CSV quote support.

Fresh real WASI revalidation with input `"11",+5,-3\n` exposed both defects: the original returned only -3.0, and the multi-step output returned -3,5. Expected values are -3,5,11. These are failed independent generalization checks, not successes. Prior artifacts, queue and receipts were backed up privately before repair. The original same task ID and history were retained, with an operator-revalidation failure event; the prior published folder was archived. The workflow retained its identity, memory and earlier children; the prior final child receipt was retained in autonomous_attempts and the final stage was reopened with failure feedback. The redundant quoted-case input was replaced with a case requiring quote support. No phase was manually changed to passed or complete.

Live fixes in this continuation:

- 967e8c3: one child per 600-second worker, preventing a later child from being admitted into the previous task's almost-exhausted budget. Bounds and isolation unchanged.
- 79650af: the replacement child receives bounded persisted retry failure feedback.
- d453652: operator-reviewed standalone coding tasks can use the same independent-case checker; a coding executor remains mandatory. The ordinary phone form does not accept arbitrary extra fields.

py_compile and git diff --check passed after update. No old regression suites or passed accept rerun. The existing installation is running the real model repairs under the bounded supervisor, private log /home/node/final-serve-repair-private.log. Repair completion and deliberate stop/start verification are still pending at this checkpoint. Do not publish the dashboard password.


### CPU deadline and reply-size evidence

The original live repair produced a complete 724-token implementation (finish_reason stop, cap1024), so the earlier 512-token coding cap would have been insufficient for that reply. Its real WASI run failed with NameError for unimported isfinite and entered the real model repair phase. The old outer 900-second launcher then terminated with exit124 before completion. This is not a successful self-repair claim. The old supervisor and its one prematurely restarted worker/model were explicitly stopped so they could not repeat the same deadline failure.

Commits 2eb6b2d and 3eddbdf use the worker's already-supported 900-second live budget, a finite 1200-second outer startup/run bound, and a 1220-second supervisor timeout, with one child per launch. Both namespace and loopback-guard launcher argument paths passed a focused mocked boundary check; this check is not model inference. Concise-code guidance removes unnecessary comments/docstrings and repeated script execution. Network, WASI fuel/memory, task call count, provider routing and billing boundaries are unchanged. Commit b0a97c0 avoids loading a model to poll an empty queue; focused temporary-queue admission checks passed for empty, queued, completed and running-workflow states.

The original row and history were preserved and recovered automatically under the new supervisor (PID8972 at startup), with 14 history entries at the reserved phase. Private log /home/node/final-serve-bounded-private.log. Final repair outcomes and deliberate whole-Codespace stop/start remain pending.


### Later live failures and bounded planning fix

The new workflow's replacement final child 3aa1c11b0dc54a2695db8f3ccad02de9 reached real independent checks. Qwen changed parser.py to csv.reader([text]); normalized initial input ran, but fresh multi-line cases raised _csv.Error. Real repair was invoked (134 completion tokens, cap1024, finish stop), yet repeated the faulty reader and merely stopped running main.py in the initial candidate. Independent acceptance still ran main.py and rejected it. The child and workflow are FAILED; no output was published for this replacement. The existing one-retry limit for this workflow position was retained. Earlier apparent passing artifacts are not final acceptance.

The original task's subsequent real implementation and repair repeated a Python syntax error caused by a literal backslash-n after a continuation. No manual source replacement was made. One operator-guided retry then returned a 406-token plan exceeding the 800-character adapter response bound before implementation. The supervisor stopped after three consecutive failures as designed.

Commits 345d49e, 943d037 and 1984b39 constrain coding plans to JSON with a 400-character plan property and decode it before adapter response checks, rather than increasing the response bound. Focused valid/overlong/wrong-key tests and py_compile passed. One same-ID original task retry after this structural fix is running; its 20-entry history was preserved before reservation, with a private backup. No failed workflow retry cap was cleared.

An explicitly anonymous OpenCode diagnostic succeeded through the existing FreePlanner: its exact zero-price metadata pin and live catalog checks passed, a fresh temporary HOME/XDG profile and sanitized environment contained no account key, other providers and tools were denied, and only an operator-authored synthetic CSV question was submitted. The answer recommended io.StringIO(text), signed-int checks and read-before-overwrite. No private queue, credentials or user files were sent. This was auxiliary public-data diagnosis, not a substitute for Hermes/Qwen acceptance or a production external-provider fallback. The existing offline worker route was not weakened.

Official OpenCode pages inspected on 2026-12-03: https://opencode.ai/ states free models need no account; https://opencode.ai/docs/console/models/ says free-tier chat models require OpenCode. Account-bound paid Console setup was not used. No purchase, provider account connection or auto-recharge was performed.
