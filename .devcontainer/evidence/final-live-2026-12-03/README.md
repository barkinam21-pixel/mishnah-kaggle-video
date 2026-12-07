# Real live evidence — NOT READY

The documented real Hermes/Qwen/WASI accept trial passed. Both later CSV tasks failed independent final acceptance. This folder must not be presented as completed deployment acceptance.

- queue-evidence.json preserves the same original ID, its 23-entry history, the multi-step workflow, synthetic memory snapshot and failed child histories.
- independent-revalidation.json records fresh real WASI observations: quoted/signed normal CSV works in the original final candidate apart from a summary newline, but no-valid-number input is wrong. The complex final repair repeats csv.reader([text]) and fails multi-line input.
- prior-passed-artifacts contains earlier model-passing stages only. The initial tests masked missing quote support by duplicating the quoted value unquoted. These are historical artifacts, not final acceptance.
- real-accept-artifacts and artifact-sha256.json contain the genuine passing small acceptance and independently reread hashes.
- real-restart.json records actual whole-Codespace stop/start: kernel boot ID changed; queue/history/memory table digest, stored artifact bytes and installed asset metadata matched. Both failed states persisted. The dashboard password rotated.
- budget-observation.json records zero billable Codespaces usage and the still-blocked zero-dollar budget after restart.

The private dashboard supervisor was restarted as PID 1320; it listens only on 127.0.0.1:8765, with GitHub port visibility private. It does not load a model while this queue has no pending work. The session password is only in the private /home/node/final-phone-private.log, never in these files. Browser visual access to the private app origin remains unverified because the cloud-browser policy rejected it earlier; that origin was not retried or bypassed.

Continue from the same branch and existing installation. Do not rerun the passed small accept or the old nine regressions without a compatibility reason. Do not clear failed histories, reset retry counters, mark a task passed manually, change M3, enable paid fallback or send private data to an external model. The remaining work is reliable model-generated CSV repair and independently passing the existing cases, followed by actual phone UI acceptance. A real anonymous zero-price OpenCode public-data diagnostic was available, but no production external-provider fallback was enabled and the offline worker boundary remains intact.
