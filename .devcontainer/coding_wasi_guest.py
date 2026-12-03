"""CPython WASI bootstrap with a bounded, text-oriented virtual workspace."""
import builtins
import contextlib
import importlib.util
import io
import json
import os
import re
import sys
import traceback

if 'syntax_diagnostic' not in globals():
    from coding_syntax import syntax_diagnostic

MAX_FILE = 32_768
MAX_TOTAL = 65_536
MAX_FILES = 8
MAX_LOG = 8192
NATIVE_OPEN = io.open


class Workspace:
    def __init__(self, files):
        self.files = {}
        for name, value in files.items():
            self.store(name, value.encode())

    def store(self, name, value):
        if len(value) > MAX_FILE:
            raise OSError("Workspace file byte limit")
        if name not in self.files and len(self.files) >= MAX_FILES:
            raise OSError("Workspace file count limit")
        if len(value) + sum(len(v) for f, v in self.files.items() if f != name) > MAX_TOTAL:
            raise OSError("Workspace aggregate byte limit")
        self.files[name] = value

    def open(self, path, mode="r", buffering=-1, encoding=None, errors=None,
             newline=None, closefd=True, opener=None):
        name = os.fsdecode(path)
        if name.startswith("/work/"):
            name = name[len("/work/"):]
        elif name.startswith("/"):
            return NATIVE_OPEN(path, mode, buffering, encoding, errors, newline, closefd, opener)
        if name.startswith("./"):
            name = name[2:]
        if not 1 <= len(name) <= 96 or not all(
            re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", part) for part in name.split("/")
        ):
            raise PermissionError("Path outside virtual workspace")
        if not closefd or opener is not None or mode not in {
            "r", "rt", "rb", "w", "wt", "wb", "a", "at", "ab", "x", "xt", "xb",
        }:
            raise ValueError("Unsupported virtual file open mode")
        if mode[0] == "r":
            if name not in self.files:
                raise FileNotFoundError(name)
            handle = io.BytesIO(self.files[name])
        else:
            if mode[0] == "x" and name in self.files:
                raise FileExistsError(name)
            initial = self.files.get(name, b"") if mode[0] == "a" else b""
            self.store(name, initial)
            handle = Writer(self, name, initial, mode[0] == "a")
        if "b" in mode:
            return handle
        return io.TextIOWrapper(handle, encoding=encoding or "utf-8", errors=errors,
                                newline=newline, write_through=True)

    def find_spec(self, fullname, path=None, target=None):
        name = fullname.replace(".", "/")
        for pathname, package in ((name + ".py", False), (name + "/__init__.py", True)):
            if pathname in self.files:
                return importlib.util.spec_from_loader(fullname, self, origin=pathname, is_package=package)
        return None

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        path = module.__spec__.origin
        module.__file__ = path
        exec(compile(self.files[path], path, "exec"), module.__dict__)


class Writer(io.BytesIO):
    def __init__(self, workspace, name, initial, append):
        super().__init__(initial)
        self.workspace, self.name, self.append = workspace, name, append

    def write(self, data):
        data = bytes(data)
        if self.append:
            self.seek(0, io.SEEK_END)
        position = self.tell()
        if position + len(data) > MAX_FILE:
            raise OSError("Workspace file byte limit")
        original = self.getvalue()
        value = original[:position].ljust(position, b"\0") + data + original[position + len(data):]
        self.workspace.store(self.name, value)
        return super().write(data)

    def truncate(self, size=None):
        size = self.tell() if size is None else size
        if not 0 <= size <= MAX_FILE:
            raise OSError("Workspace file byte limit")
        self.workspace.store(self.name, self.getvalue()[:size])
        return super().truncate(size)

    def getbuffer(self):
        raise io.UnsupportedOperation("Virtual file buffer")


class Log(io.TextIOBase):
    def __init__(self):
        self.parts = []
        self.size = 0

    def write(self, text):
        self.size += len(text.encode())
        if self.size > MAX_LOG:
            raise OSError("Script output limit")
        self.parts.append(text)
        return len(text)


def main(request):
    diagnostic = syntax_diagnostic(request["files"])
    if diagnostic is not None:
        return {"error": diagnostic}
    if request["step"] is None:
        return {"files": request["files"]}
    workspace = Workspace(request["files"])
    path = request["step"]
    source = workspace.files[path]
    log = Log()
    builtins.open = io.open = workspace.open
    sys.meta_path.append(workspace)
    sys.argv = [path]
    try:
        with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
            try:
                exec(compile(source, path, "exec"), {"__name__": "__main__", "__file__": path})
            except SystemExit as exc:
                if exc.code not in (None, 0):
                    raise
        return {"files": {name: content.decode() for name, content in workspace.files.items()}}
    except BaseException:
        return {"error": (path + ": " + traceback.format_exc(limit=4)[-400:] +
                          "\n" + "".join(log.parts)[-80:])[:500]}


if __name__ == "__main__":
    request = json.load(sys.stdin)
    print(json.dumps(main(request), ensure_ascii=True))
