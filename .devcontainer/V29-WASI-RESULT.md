# V29 Wasmtime/WASI execution

The optional WASI backend runs the pinned CPython guest in Wasmtime without creating Linux namespaces. The existing Bubblewrap backend is still the default. Set `PILOT_CODING_WASI_ROOT` to an absolute directory to select WASI. A bad path, failed archive digest, unexpected import or failed preflight blocks work. The worker never falls back from the selected backend.

## Runtime and capability boundary

- The verified Linux x86-64 Wasmtime Python wheel is version 51.0.0. Its size is 9,533,374 bytes and SHA-256 is `cb4a48bae3de3c0ca99a67e05debbe4bfe48bea7f25ac71ee42fb3fd681ef93c`. [PyPI metadata](https://pypi.org/pypi/wasmtime/51.0.0/json)
- The CPython 3.14.9 guest is Brett Cannon's third-party WASI SDK 24 release artifact from tag commit `0b7e79eccfe7d2c0024d34ccd6c8865dfb72ebf9`. Its archive includes the PSF license, a Python standard library and `python.wasm`. Its size is 14,333,948 bytes and SHA-256 is `8de7834105edef8db8a13299e2587cf8945021dd8764f2691d83bbc25129dfa2`. These checks establish artifact identity against the publisher's metadata. An independent source rebuild was outside this validation. [Guest release](https://github.com/brettcannon/cpython-wasi-build/releases/tag/v3.14.9)
- The outer process starts with a clean environment and no inherited descriptors beyond its explicit protocol pipes. Each step gets a fresh store with an explicit interpreter command, empty guest environment, input data and bounded output. Its only directory capability is a read-only preopen of the pinned standard library. There are no preopened sockets, WASI HTTP imports, host process or native extension bridges, or writable host directories.
- The virtual workspace supports Python `open`, common `pathlib` text and binary reads/writes, and workspace-local Python imports. Native filesystem calls cannot access that workspace. The backend does not implement a POSIX filesystem, shell, subprocesses, native extensions or third-party packages.
- The guest workspace allows up to 8 files, 32 KiB per file and 64 KiB aggregate. Intermediate snapshots and exported files are checked outside the guest. The guest log is capped at 8 KiB and raw stdout and stderr at 512 KiB per stream. Each store has a 96 MiB linear memory ceiling and 5 billion units of Wasmtime fuel. One worker process has an 18 CPU-second, 3 GiB virtual address space and 20 wall-second ceiling, including archive checks and compilation. The remaining queue time can shorten the wall-clock ceiling. Temporary files are owned and cleaned by the host caller.

## Focused cloud verification

The Codespace remained off. The runner executed the actual pins in the separate Codex cloud workspace. The cases covered new CSV inputs and a separate test step, denied host canary access and traversal, read-only standard library, denied symlink, socket and subprocess operations, empty guest environment, checksum failure, and file count, aggregate bytes, linear memory, fuel, wall-clock and output limits. Failed steps returned no artifacts. No prior regression suite was run.

The exact pinned Qwen weights and llama-server archive were SHA-256 verified before the authenticated local benchmark. The probe returned HTTP 401 for a bogus key and HTTP 200 for the genuine key. On a demanding request for a CSV implementation and seven unit tests, the old 512-token cap and the new 1,024-token cap both stopped with `finish_reason=length` at their respective ceilings. The new cap applies only to coding implementation and repair, and the character cap is 6,000. Hermes planning and verification remain at 512 tokens. Coding generation uses one Hermes iteration per phase and the queue still allows at most five planner calls. Incomplete responses and reported over-budget coding responses are rejected. No paid model or external inference was used.

The synthetic queue used actual authenticated Qwen inference through the existing loopback chat endpoint. Qwen's initial program omitted a leading plus sign on an unseen CSV input. Two repair generations (658 and 678 tokens) were rejected for duplicate file edits. The revised protocol maps paths to contents and rejects conflicting values. For the follow-up, the harness reused the initial real Qwen plan and candidate, sent the independent counterexample to Qwen, and executed its new 360-token repair in Wasmtime. The repaired program matched independent oracles on the original input and both unseen cases in fresh stores. Qwen verification completed at 73 tokens with a 512-token ceiling, the synthetic queue reached `passed`, and independent reads of `input.txt`, `main.py` and `note.txt` matched their manifest SHA-256 values. The system Python launcher also passed WASI preflight under the existing loopback guard. The temporary local model was shut down at the end of validation. The Hermes launcher integration and production task still need their first live verification in the existing Codespace.

## Existing Codespace verification

After confirming zero blocked spending and a private dashboard port, make these two archives available in a private directory. The runtime verifies and unpacks them into temporary storage itself, so no packages need to be installed into Hermes:

```sh
umask 077
mkdir -p "$HOME/.agent-cloud-pilot-v11/wasi-v29"
cd "$HOME/.agent-cloud-pilot-v11/wasi-v29"
curl -fLO 'https://github.com/brettcannon/cpython-wasi-build/releases/download/v3.14.9/python-3.14.9-wasi_sdk-24.zip'
curl -fLO 'https://files.pythonhosted.org/packages/37/86/b15ec450e98047a9a468f6c883ebe3fba259ea6ddd2503f20aa450c3e957/wasmtime-51.0.0-py3-none-manylinux1_x86_64.whl'
export PILOT_CODING_WASI_ROOT="$PWD"
```

From the checkout, run `python3 .devcontainer/test_v29_wasi.py` and then the existing gated service launcher with that environment variable. The recorded task and production queue were untouched in this round. Preserve the original row and failed history before a targeted retry of task `0d317420e2bb474e8f93360a5c497bbb`. The next live acceptance is the same Hermes/Qwen route, real task completion, independent output and manifest hashes, and actual shutdown and restart persistence.
