# V29 isolated coding worker

The mobile worker uses the same queue, task IDs, leases, retained history, authenticated local Hermes/Qwen route and atomic artifact manifests. The planner returns bounded JSON describing file creations or replacements, up to two Python script steps, and artifact paths. It gets the failed candidate and bounded diagnostics for one repair attempt. The retry starts from the original files. The same five-call ceiling and 512-token Hermes generation cap apply. Existing direct callers of the text-operation executor retain that capability.

Generated code runs in a fresh Bubblewrap sandbox. The sandbox has its own user, PID, IPC, UTS and network namespaces. Its mounts expose system Python and its libraries read-only, along with a read-only bootstrap, /dev/null and a size-limited writable workspace. The checkout, model, queue, host home, environment variables and process table are absent. The bootstrap applies seccomp and per-process limits to each script and accepts only bounded regular UTF-8 artifacts. The worker runs a preflight before loading the model and reserving queue work. Missing Bubblewrap, failed namespace setup or failed seccomp blocks processing. The planner's existing loopback guard does not grant execution rights to generated code.

## Verification in the existing Codespace

Run the focused test with the existing environment and binaries:

```sh
python3 .devcontainer/test_v29_coding.py
```

It checks queue repair and manifest SHA-256, workspace isolation, forbidden sockets and child processes, symlink and FIFO rejection, two unseen numeric inputs, and a separate program and test that computes a sum of squares. The queue test uses an injected executor and scripted planner to exercise the failure and repair states deterministically. The kernel tests run static programs through the production sandbox. Both have independent assertions. A real Hermes generation and repair still require live validation.

The full check requires an existing non-setuid Bubblewrap at /usr/bin/bwrap with user namespaces and tmpfs mounts permitted, a system Python at /usr/bin/python3, and libseccomp.so.2. If preflight fails, preserve the queue and diagnose the host capability. Do not switch to an unisolated runner. No installation or rebuild is part of this change.

After the focused checks pass, run the existing service with the existing model and queue. Archive a failed target row before any targeted requeue. Validate the model-generated program in fresh isolated runs with new inputs and independent assertions, and recompute artifact hashes against the saved manifest. The planner's goal verdict and substring check do not replace those independent checks. Perform any live shutdown and restart verification only after obtaining a real passing result.
