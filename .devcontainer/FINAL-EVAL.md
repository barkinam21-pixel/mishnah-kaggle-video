# Hermes paired evaluation

Use the same evaluator for both revisions. The offline command imports two trusted Git snapshots, disables child processes and outbound socket connections in the test process, clears inherited environment variables for the app, and never calls a model. It requires Python 3.11+, python-docx and openpyxl. Run from the repository root.

```bash
set -euo pipefail
base=c3ef3feb5152ae1cb33aa405d50e3f195a047ee5
candidate=ec30ed2ce28cb82eed0d93c1c88835f84dc61f75
bench=$(mktemp -d)
for sha in "$base" "$candidate"; do
    mkdir "$bench/$sha"
    git archive "$sha":.devcontainer | tar -xf - -C "$bench/$sha"
    git rev-parse --verify "$sha^{commit}" > "$bench/$sha/revision"
done
python3 -I -B .devcontainer/pilot_final_eval.py "$bench/$base" "$bench/$candidate" --pairs 30 > "$bench/report.json"
```

## What counts

Two tasks per category use fixed prompts in `TASKS`. The Hebrew tasks check query ranking in a real temporary SQLite chat and local arithmetic with grouped numbers. A missed local calculation counts as a failure without trying a model. All other tasks exercise the actual request loop with scripted responses. Lookup data is synthetic, and the model requests a second read in one round only when the application advertises that option. The harness injects an unsupported URL, invalid Python and incomplete action JSON to test recovery. File checks reopen the actual outputs, validate ZIP integrity, compare Python syntax trees to an exact requested definition, check Word heading and paragraph text, inspect all 402 worksheet cells, and compare two JSON totals. Generated Python is never executed.

Every two-element metric shows the baseline first. One warm-up run per revision is discarded. Order alternates between repetitions. The timer covers the history worker, local calculation or request loop, excluding fixture setup and scoring. Scripted call counts measure the outer conversation rounds. They omit transport retries. The timing comparison uses only tasks that passed **every run on both sides**. The paired delta subtracts each baseline total from the corresponding candidate total. A negative median indicates reduced measured time on that subset. Candidate task failures produce a nonzero exit. Review the speed and call metrics separately.

Repeated rehearsals assess orchestration and latency variance. They do not increase task diversity or establish provider intelligence, live research quality, billing, user-perceived response time or deployment readiness.

## Scoring an authorized recorded comparison

`python3 -I -B .devcontainer/pilot_final_eval.py --captures BEFORE AFTER` reads two local directories. This mode never imports either app. It cannot establish that a capture came from a live deployment. Retain the independently verified revision, model, budget checks and original evidence privately. Use only fresh isolated evaluation chats and approved collections. Never send account details or credentials to this scorer.

Each directory contains a `revision` text file with the full commit ID and an `observations.json` array. Each element maps **all** ten task IDs to objects with `prompt` matching `TASKS`, `state`, `reply`, `ms` (positive submission-to-final-response time with the same clock boundary on both sides) and `calls` (observed outer conversation rounds, integer). Missing telemetry must stay unknown. Do not substitute a zero. Place only each task's downloaded outputs under `0/<task>/`, `1/<task>/` and so on. Create empty directories for tasks with no downloads. Use the same history in `HISTORY` for recall and input files in `SEEDS` for both multistep tasks. The recorder must preserve those inputs outside the downloaded-output set. Compare a single model and provider across both revisions, using identical prompts and independent fresh chats. Record service retries and time to first visible answer separately when available.
