"""Run pinned CPython in Wasmtime, with WASI read capabilities only."""
import hashlib
import json
import os
import ctypes
from pathlib import Path
import resource
import signal
import stat
import sys
import zipfile

GUEST = ("python-3.14.9-wasi_sdk-24.zip", 14_333_948,
         "8de7834105edef8db8a13299e2587cf8945021dd8764f2691d83bbc25129dfa2")
WHEEL = ("wasmtime-51.0.0-py3-none-manylinux1_x86_64.whl", 9_533_374,
         "cb4a48bae3de3c0ca99a67e05debbe4bfe48bea7f25ac71ee42fb3fd681ef93c")
FUEL = 5_000_000_000
MEMORY = 96 * 1024 * 1024
MAX_STREAM = 512 * 1024
GUARD = Path(__file__).with_name("coding_wasi_guest.py")
SYNTAX = Path(__file__).with_name("coding_syntax.py")
# Exact WASIp1 function surface of the audited, pinned interpreter.
IMPORTS = frozenset("""
args_get args_sizes_get environ_get environ_sizes_get clock_res_get clock_time_get
fd_advise fd_close fd_datasync fd_fdstat_get fd_fdstat_set_flags fd_filestat_get
fd_filestat_set_size fd_filestat_set_times fd_pread fd_prestat_get fd_prestat_dir_name
fd_pwrite fd_read fd_readdir fd_seek fd_sync fd_tell fd_write path_create_directory
path_filestat_get path_filestat_set_times path_link path_open path_readlink
path_remove_directory path_rename path_symlink path_unlink_file
poll_oneoff proc_exit sched_yield random_get sock_accept sock_recv sock_send sock_shutdown
""".split())


def require_parent(parent):
    """Do not leave a guest executing after its worker dies."""
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(1, signal.SIGKILL, 0, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), "Cannot bind WASI host to worker lifetime")
    if os.getppid() != parent:
        raise RuntimeError("WASI worker exited before host initialization")


def extract(source, destination, pin):
    name, size, sha = pin
    with (source / name).open("rb") as archive_file:
        if os.fstat(archive_file.fileno()).st_size != size or hashlib.file_digest(archive_file, "sha256").hexdigest() != sha:
            raise RuntimeError("WASI archive checksum mismatch: " + name)
        archive_file.seek(0)
        with zipfile.ZipFile(archive_file) as archive:
            items = archive.infolist()
            if len(items) > 5000 or sum(i.file_size for i in items) > 96 * 1024 * 1024:
                raise RuntimeError("WASI archive unpacked size limit")
            for item in items:
                raw = item.filename.rstrip("/")
                mode = stat.S_IFMT(item.external_attr >> 16)
                if not raw or raw.startswith("/") or ".." in raw.split("/") or mode not in (0, stat.S_IFDIR, stat.S_IFREG):
                    raise RuntimeError("Unsafe WASI archive member")
                archive.extract(item, destination)


def guest_step(w, engine, linker, module, stdlib, directory, request):
    source = directory / "request.json"
    source.write_text(json.dumps(request))
    output = directory / "result.json"
    stderr = directory / "stderr"
    exit_code = 0
    with w.Store(engine) as store:
        store.set_limits(memory_size=MEMORY, memories=1, instances=1, tables=1)
        store.set_fuel(FUEL)
        wasi = w.WasiConfig()
        wasi.argv = ["/usr/local/python.wasm", "-I", "-S", "-B", "-c", SYNTAX.read_text() + "\n" + GUARD.read_text()]
        wasi.env = []
        wasi.stdin_file = str(source)
        wasi.stdout_file = str(output)
        wasi.stderr_file = str(stderr)
        wasi.preopen_dir(str(stdlib), "/usr/local/lib", fs_mutable=False)
        store.set_wasi(wasi)
        try:
            linker.instantiate(store, module).exports(store)["_start"](store)
        except w.Trap as exc:
            code = exc.trap_code
            return {"error": "WASI fuel exhausted" if code == w.TrapCode.OUT_OF_FUEL else "WASI execution trapped"}
        except w.ExitTrap as exc:
            exit_code = exc.code
        except w.WasmtimeError as exc:
            raise RuntimeError("WASI interpreter could not start: " + str(exc).replace(str(directory), "<runtime>")[:350]) from None
    if output.stat().st_size >= MAX_STREAM or stderr.stat().st_size >= MAX_STREAM:
        return {"error": "WASI output limit"}
    if exit_code:
        return {"error": "WASI interpreter exited: " + stderr.read_bytes()[-400:].decode(errors="replace")}
    try:
        return json.loads(output.read_bytes())
    except (ValueError, UnicodeError):
        return {"error": "Invalid WASI result or output exceeded limit"}


def run(root, directory, request):
    extract(root, directory / "wheel", WHEEL)
    extract(root, directory / "guest", GUEST)
    sys.path.insert(0, str(directory / "wheel"))
    import wasmtime as w

    config = w.Config()
    config.consume_fuel = True
    config.parallel_compilation = False
    config.wasm_threads = False
    config.memory_init_cow = False
    config.memory_reservation = MEMORY
    with w.Engine(config) as engine, w.Linker(engine) as linker:
        linker.define_wasi()
        wasm = directory / "guest/python.wasm"
        with w.Module.from_file(engine, wasm) as module:
            imports = {item.name for item in module.imports
                       if item.module == "wasi_snapshot_preview1" and isinstance(item.type, w.FuncType)}
            if imports != IMPORTS or len(module.imports) != len(IMPORTS):
                raise RuntimeError("Unexpected WASI imports")
            # Only stdout and stderr are writable capabilities inside the guest.
            resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_STREAM, MAX_STREAM))
            files = request["files"]
            # Even export-only candidates must compile every Python source.
            for step in request["steps"] or [None]:
                if step is not None and step not in files:
                    return {"error": "Next script missing from workspace"}
                result = guest_step(w, engine, linker, module, directory / "guest/lib", directory,
                                    {"files": files, "step": step})
                if "error" in result:
                    return result
                files = result["files"]
                if (not isinstance(files, dict) or len(files) > 8
                        or any(not isinstance(v, str) or len(v.encode()) > 32_768 for v in files.values())
                        or sum(len(v.encode()) for v in files.values()) > 65_536):
                    return {"error": "Invalid WASI workspace snapshot"}
            if any(name not in files for name in request["outputs"]):
                return {"error": "Missing WASI artifact"}
            return {"files": {name: files[name] for name in request["outputs"]}}

if __name__ == "__main__":
    require_parent(int(sys.argv[3]))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    # Independent CPU and virtual-address limits for the compiler/host process.
    resource.setrlimit(resource.RLIMIT_CPU, (18, 18))
    resource.setrlimit(resource.RLIMIT_AS, (3 * 1024**3, 3 * 1024**3))
    print(json.dumps(run(Path(sys.argv[1]), Path(sys.argv[2]), json.load(sys.stdin))))
