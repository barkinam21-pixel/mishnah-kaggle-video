# V19: no external inference account needed

V18's remaining provider billing blocker can be avoided for bounded tasks by running a GGUF model on the CPU inside the existing Codespace. This is a candidate path, not yet a live local inference result. Qwen3-4B-Instruct-2507 (Apache-2.0 upstream) has a community Q4_K_M quantization of about 2.5 GB; its actual latency/quality and compatibility with the current Codespace must be measured.

- Upstream model: https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507
- Quantization: https://huggingface.co/bartowski/Qwen_Qwen3-4B-Instruct-2507-GGUF
- Pinned CPU release: https://github.com/ggml-org/llama.cpp/releases/tag/b12909
- Codespaces billing: https://docs.github.com/en/billing/concepts/product-billing/github-codespaces

The runtime archive is pinned to the SHA-256 published in its GitHub release. During preparation, the Hugging Face API must return the exact model file's size and SHA-256 plus an immutable repository revision; otherwise fail closed. Download the one public weight file, verify size and checksum, and keep it outside Git. No external inference API key, no account credit or paid fallback. Do not download until the account's current $0 blocked budget and remaining included storage and compute have been checked. The 2.5 GB model counts toward Codespaces storage; CPU time still counts toward the included compute quota. Do not leave a Codespace active unnecessarily.

## Work handoff

Use only the existing V16 Codespace if its current included allowance and $0 blocked budget are still verified; stop the previous dashboard process cleanly and retain its queue and task outputs. Fetch V19 and switch to the branch without discarding local changes. Keep 8765 Private and do not forward 8081. Set confirmation flags only after independent verification. Run the following in that existing Codespace, not on a personal PC:

```sh
git fetch origin agent-cloud-pilot-v19
git switch agent-cloud-pilot-v19
PILOT_ZERO_BUDGET_CONFIRMED=1 PILOT_PRIVATE_PORT_CONFIRMED=1 python3 .devcontainer/local_cpu.py prepare
PILOT_ZERO_BUDGET_CONFIRMED=1 PILOT_PRIVATE_PORT_CONFIRMED=1 python3 .devcontainer/local_cpu.py serve
```

Confirm process memory, CPU usage, actual model readiness, successful bounded file task from the phone-sized dashboard, resulting files and independent expected content. No private input. No M3 changes. No Hermes integration yet; after local inference works, investigate configuring Hermes with the local endpoint and no remote fallbacks; do not enable its arbitrary tools. V19 doesn't create an always-on host or a general agent, and does not bypass the Codespaces idle timeout. The local transport CI uses scripted localhost replies; it does not download a model or run real inference. This path is optional if a provider-level zero-spend route can be verified later.
