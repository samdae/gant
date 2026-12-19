"""Watch the two Windows PostgreSQL processes. Run with pythonw.exe -I -S."""

import argparse
import ctypes
import logging
import os
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from ctypes import wintypes
from dataclasses import dataclass
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG = logging.getLogger("database-guard")
POLL = 30
START_WAIT = 90
LOOPBACK = "127.0.0.1"
WAIT_TIMEOUT = 258


class Deferred(Exception):
    """Only constant, credential-free reasons are logged."""


if os.name == "nt":
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)

    def _api(name, result, *args):
        func = getattr(kernel, name)
        func.argtypes = args
        func.restype = result
        return func

    handle, dword, boolean = wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL
    open_process = _api("OpenProcess", handle, dword, boolean, dword)
    image_name = _api("QueryFullProcessImageNameW", boolean, handle, dword, wintypes.LPWSTR, ctypes.POINTER(dword))
    create_mutex = _api("CreateMutexW", handle, ctypes.c_void_p, boolean, wintypes.LPCWSTR)
    wait = _api("WaitForSingleObject", dword, handle, dword)
    release_mutex = _api("ReleaseMutex", boolean, handle)
    close = _api("CloseHandle", boolean, handle)
    set_error_mode = _api("SetErrorMode", wintypes.UINT, wintypes.UINT)
    get_error_mode = _api("GetErrorMode", wintypes.UINT)


@contextmanager
def launcher_lock(name):
    mutex = create_mutex(None, False, name)
    if not mutex:
        raise Deferred("launcher mutex unavailable")
    try:
        if wait(mutex, 0) not in (0, 0x80):  # acquired or abandoned by a previous launcher
            raise Deferred("another launcher is active")
        try:
            yield
        finally:
            release_mutex(mutex)
    finally:
        close(mutex)


def process_alive(pid, expected):
    # A reused or inaccessible PID is not evidence that the server is down.
    proc = open_process(0x100000 | 0x1000, False, pid)  # SYNCHRONIZE + QUERY_LIMITED_INFORMATION
    if not proc:
        if ctypes.get_last_error() == 87:  # ERROR_INVALID_PARAMETER for a nonexistent PID
            return False
        raise Deferred("process identity unavailable")
    try:
        state = wait(proc, 0)
        if state == 0:
            return False
        size = dword(32768)
        image = ctypes.create_unicode_buffer(size.value)
        if state != WAIT_TIMEOUT or not image_name(proc, 0, image, ctypes.byref(size)):
            raise Deferred("process identity unavailable")
        if Path(image.value) != expected:
            raise Deferred("PID belongs to another executable")
        return True
    finally:
        close(proc)


@dataclass(frozen=True)
class Cluster:
    runtime: Path
    port: int
    tools: Path
    mutexes: tuple[str, ...]

    @property
    def data(self):
        return self.runtime / "pgdata"

    @property
    def control(self):
        return self.tools / "pg_ctl.exe"


def targets(local):
    if not local.is_absolute() or local.drive.startswith("\\\\"):
        raise Deferred("unexpected local application directory")
    tools = local / "TradingAgentsDeploy/pgsql/bin"
    return (
        Cluster(local / "TradingAgentsForecastLab", 55434, tools, (r"Local\TradingAgentsForecastLabStart",)),
        Cluster(local / "TradingAgentsV3", 55436, tools, (r"Local\TradingAgentsV3Sharedcore", r"Local\TradingAgentsV3Start")),
    )


def inspect(cluster):
    """Return absent only on definite absence. Never query a healthy server over TCP."""
    data = cluster.data
    postgres = cluster.tools / "postgres.exe"
    version = data / "PG_VERSION"
    for path in (cluster.control, postgres, version, data / "global/pg_control", data / "postgresql.conf"):
        if not path.is_file() or path.resolve(strict=True) != path:
            raise Deferred("invalid cluster or executable path")
    if version.read_text(encoding="ascii").strip() != "17":
        raise Deferred("unexpected PostgreSQL version")
    pidfile = data / "postmaster.pid"
    if pidfile.resolve() != pidfile:
        raise Deferred("unexpected PID file path")
    try:
        lines = pidfile.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return "absent"
    if (len(lines) < 6 or not lines[0].isascii() or not lines[0].isdecimal()
            or not 0 < int(lines[0]) < 2**32 or Path(lines[1]) != data
            or lines[3] != str(cluster.port) or lines[5] != LOOPBACK):
        raise Deferred("unexpected or incomplete postmaster identity")
    if not process_alive(int(lines[0]), postgres):
        return "absent"
    return "healthy" if len(lines) >= 8 and lines[7].strip() == "ready" else "transitioning"


def check_port(port):
    # Exclusive bind checks for other listeners without connecting or serving traffic.
    try:
        for family, addr in ((socket.AF_INET, "0.0.0.0"), (socket.AF_INET6, "::")):
            if family == socket.AF_INET6 and not socket.has_ipv6:
                continue
            with socket.socket(family, socket.SOCK_STREAM) as probe:
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                if family == socket.AF_INET6:
                    probe.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
                probe.bind((addr, port))
    except OSError:
        raise Deferred("port occupied or unavailable") from None


def start(cluster):
    logfile = cluster.runtime / "logs/postgres.log"
    if logfile.resolve() != logfile or not logfile.parent.is_dir():
        raise Deferred("unexpected server log path")
    check_port(cluster.port)
    # pg_ctl owns stale PID handling. No stop, kill, initdb or PID file removal.
    command = [
        cluster.control, "start", "-w", "-t", str(START_WAIT), "-D", cluster.data, "-l", logfile,
        "-o", f"-h {LOOPBACK} -p {cluster.port}",
    ]
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "APPDATA", "LOCALAPPDATA", "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "USERPROFILE",
    }}
    env["PATH"] = os.pathsep.join([str(cluster.tools), str(Path(os.environ["SystemRoot"]) / "System32")])
    done = subprocess.run(
        command, cwd=cluster.tools, env=env, timeout=START_WAIT + 15,
        creationflags=subprocess.CREATE_NO_WINDOW, stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    if done.returncode:
        raise Deferred(f"pg_ctl exited {done.returncode}")


def check(cluster):
    status = inspect(cluster)
    if status != "absent":
        return status
    time.sleep(2)
    with ExitStack() as stack:
        for name in cluster.mutexes:
            stack.enter_context(launcher_lock(name))
        status = inspect(cluster)
        if status != "absent":
            return status
        LOG.warning("port=%d down, requesting guarded start", cluster.port)
        start(cluster)
        status = inspect(cluster)
        if status == "absent":
            raise Deferred("server absent after start")
        return status


def monitor(cluster, once):
    previous = None
    delay = POLL
    while True:
        try:
            status = check(cluster)
        except Deferred as exc:
            status = str(exc)
        except Exception as exc:
            # Never include raw errors, command lines, process output or environment.
            status = type(exc).__name__
        healthy = status == "healthy"
        if status != previous:
            LOG.log(logging.INFO if healthy else logging.WARNING, "port=%d %s", cluster.port, status)
            previous = status
        if once:
            if sys.stdout is not None:
                print(f"port={cluster.port} {status}", flush=True)
            return healthy
        if status in ("healthy", "transitioning"):
            delay = POLL
        time.sleep(delay)
        if status not in ("healthy", "transitioning"):
            delay = min(300, delay * 2)


def main():
    if os.name != "nt":
        raise SystemExit("Windows required")
    # Inherited by children, including during temporary DLL replacement by installers.
    set_error_mode(get_error_mode() | 0x0001 | 0x0002 | 0x8000)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="Check and recover each database once, then exit")
    args = parser.parse_args()
    clusters = targets(Path(os.environ["LOCALAPPDATA"]))
    path = clusters[0].runtime / "logs/database-guard.log"
    if path.resolve() != path:
        raise Deferred("unexpected guard log path")
    path.parent.mkdir(exist_ok=True)
    logging.raiseExceptions = False
    handler = RotatingFileHandler(path, maxBytes=512 * 1024, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    LOG.addHandler(handler)
    LOG.setLevel(logging.INFO)
    with ThreadPoolExecutor(max_workers=len(clusters)) as pool:
        results = list(pool.map(lambda c: monitor(c, args.once), clusters))
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
