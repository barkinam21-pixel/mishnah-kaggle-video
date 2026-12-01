# V21 — corrected model download and isolated CPU smoke

V20 run 46766430385/job 143068243662 failed at model_lock() with StopIteration: the model card's abbreviated filename omitted the Qwen_ prefix used by the actual repository tree. The official file listing confirms Qwen_Qwen3-4B-Instruct-2507-Q4_K_M.gguf (2.5 GB): https://huggingface.co/bartowski/Qwen_Qwen3-4B-Instruct-2507-GGUF/tree/main. The V20 run did not download weights or execute inference.

V21 fixes the exact filename; the local lock is now bound to the repo/file/revision/SHA-256/size. The bounded CI downloads and verifies the public model/runtime, then starts the actual model and bounded file task in a new loopback-only Linux network namespace, dropping privileges and clearing inherited credentials. It tests real output independently, measures phase time and reported token counts, and cleans up. No persistent runner, secret, paid provider, or private input. Run only on the public repo's standard GitHub-hosted runner. The normal existing Codespace requires separate current zero-budget/storage/compute verification and private 8765 forwarding; port 8081 stays unforwarded.

## Hermes gate

Context7's current upstream Hermes quickstart states a hard minimum of 64,000 tokens for agent use: https://github.com/nousresearch/hermes-agent/blob/main/website/docs/getting-started/quickstart.md. Custom endpoint details: https://github.com/nousresearch/hermes-agent/blob/main/website/docs/integrations/providers.md. Verify the pinned installed revision independently; the current 8192-token local smoke is NOT a Hermes launch. Never misreport the served context.

Qwen model geometry (36 layers, 8 KV heads, 128 head dimension): https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507/blob/main/config.json. A full 65,536-token KV cache alone is about 9 GiB in f16, 4.78 GiB in q8_0, and 2.53 GiB in q4_0 (estimated raw block storage, excludes alignment/runtime/OS). q8/q4 cache support and quality at long context must be validated in this pinned runtime; do not change machine size or increase paid quota. The context gate code deliberately refuses a reported 8192-token window; its config candidate is not a deployed Hermes integration. If a genuine local 64K configuration cannot fit, investigate smaller KV architectures and use the bounded engine for now. A full agent requires separate filesystem, tool, credential and auxiliary-route isolation. No Hermes launch or paid inference in this checkpoint.

The test results must be checked in GitHub Actions; do not mark success from this document alone.
