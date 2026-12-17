"""PC 파일 읽기 — 클라우디움(문서 보안) 파일은 Release_claude 의 클라우디움 워커로 읽는다 (2026-12-17 사용자 안내).

회사 PC 의 문서는 클라우디움이 지키고 있어 허브(python.exe)가 직접 읽으면 막히거나 암호화된 내용이 나온다.
Release_claude 가 만든 워커 `dist/excel_rename_gui_v2.exe` 는 클라우디움이 믿는 이름이라 파일을 풀어서 읽을 수 있고,
127.0.0.1:<포트>(Release_claude `.env` 의 CLOUDIUM_WORKER_PORT, 없으면 8765)에서 JSON 한 줄 요청을 받는다.
  요청 {"id", "op", "args"} → 응답 {"id", "ok", "result" | "error"}
  op: ping · version · read_bytes(path, offset, length) → {data: base64, size, eof} · exists · is_file

- 워커가 떠 있으면 워커로 읽고, 안 떠 있으면 한 번 띄워 본다(창이 하나 뜬다). 그래도 안 되면 허브가 직접 읽는다.
- 읽는 대상은 호출한 쪽이 이미 허락한 파일(허브 '파일' 목록, 메일 첨부 기록)뿐이다. 이 모듈은 경로를 고르지 않는다.
"""
from __future__ import annotations

import base64
import json
import os
import socket
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any

RELEASE_ROOT = Path(os.environ.get("RELEASE_CLAUDE_DIR") or "D:/Project/devops/Release_claude")
CHUNK = 4 * 1024 * 1024
_SPAWN_LOCK = threading.Lock()
_last_spawn = [0.0]


def _env_file_port() -> str:
    try:
        for line in (RELEASE_ROOT / ".env").read_text(encoding="utf-8", errors="replace").splitlines():
            k, _, v = line.strip().partition("=")
            if k.strip() == "CLOUDIUM_WORKER_PORT":
                return v.strip().strip('"').strip("'")
    except OSError:
        pass
    return ""


def endpoint() -> tuple[str, int]:
    host = os.environ.get("CLOUDIUM_WORKER_HOST", "").strip() or "127.0.0.1"
    raw = os.environ.get("CLOUDIUM_WORKER_PORT", "").strip() or _env_file_port() or "8765"
    try:
        return host, int(raw)
    except ValueError:
        return host, 8765


def _windows() -> bool:
    return os.name == "nt" or sys.platform in ("win32", "msys", "cygwin")


def worker_exe() -> Path:
    return Path(os.environ.get("CLOUDIUM_WORKER_EXE") or RELEASE_ROOT / "dist" / "excel_rename_gui_v2.exe")


def call(op: str, args: dict[str, Any] | None = None, timeout: float = 20.0) -> Any:
    host, port = endpoint()
    line = (json.dumps({"id": uuid.uuid4().hex, "op": op, "args": args or {}}, ensure_ascii=False) + "\n").encode("utf-8")
    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.sendall(line)
        sock.settimeout(timeout)
        buf = bytearray()
        while b"\n" not in buf:
            chunk = sock.recv(1 << 20)
            if not chunk:
                break
            buf += chunk
    if not buf:
        raise OSError("클라우디움 워커 응답 없음")
    resp = json.loads(bytes(buf).split(b"\n", 1)[0].decode("utf-8"))
    if not resp.get("ok"):
        err = str(resp.get("error") or "unknown")
        if err.startswith("FileNotFoundError"):
            raise FileNotFoundError(err)
        if err.startswith("PermissionError"):
            raise PermissionError(err)
        raise OSError(err)
    return resp.get("result")


def ping(timeout: float = 0.8) -> bool:
    try:
        return call("ping", timeout=timeout) == "pong"
    except (OSError, ValueError):
        return False


def ensure(spawn: bool = True, wait_s: float = 25.0) -> dict[str, Any]:
    """워커가 응답하는지 보고, 없으면 한 번 띄운다(10분에 한 번까지)."""
    host, port = endpoint()
    if ping():
        return {"running": True, "port": port}
    exe = worker_exe()
    if not spawn or not _windows() or not exe.exists():
        return {"running": False, "port": port, "exe": str(exe), "exe_found": exe.exists()}
    with _SPAWN_LOCK:
        if ping():
            return {"running": True, "port": port}
        if time.time() - _last_spawn[0] < 600:
            return {"running": False, "port": port, "error": "방금 띄웠는데 응답이 없습니다"}
        _last_spawn[0] = time.time()
        env = dict(os.environ, CLOUDIUM_WORKER_PORT=str(port), CLOUDIUM_WORKER_HOST=host)
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        try:
            subprocess.Popen([str(exe)], cwd=str(exe.parent), env=env, creationflags=flags, close_fds=True,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as exc:
            return {"running": False, "port": port, "error": str(exc)[:200]}
        end = time.time() + wait_s
        while time.time() < end:
            if ping(0.5):
                return {"running": True, "port": port, "spawned": True}
            time.sleep(0.25)
    return {"running": False, "port": port, "spawned": True, "error": "워커를 띄웠지만 응답이 없습니다"}


def _read_via_worker(path: Path, limit: int) -> bytes:
    out = bytearray()
    offset = 0
    while True:
        res = call("read_bytes", {"path": str(path), "offset": offset, "length": CHUNK}, timeout=60)
        data = base64.b64decode(res.get("data") or "")
        out += data
        offset += len(data)
        if len(out) > limit:
            raise ValueError(f"파일이 너무 큽니다 ({int(res.get('size') or 0) // 1048576}MB)")
        if res.get("eof") or not data:
            return bytes(out)


def read_bytes(path: str | Path, limit: int = 50 * 1024 * 1024, spawn: bool = True) -> tuple[bytes, str]:
    """(내용, 읽은 방법 "worker" | "direct"). 워커로 못 읽으면 직접 읽는다."""
    path = Path(path)
    if ensure(spawn=spawn).get("running"):
        try:
            return _read_via_worker(path, limit), "worker"
        except FileNotFoundError:
            raise
        except (OSError, ValueError, KeyError) as exc:
            if isinstance(exc, ValueError) and "너무 큽니다" in str(exc):
                raise
    if path.stat().st_size > limit:
        raise ValueError(f"파일이 너무 큽니다 ({path.stat().st_size // 1048576}MB)")
    return path.read_bytes(), "direct"


def status() -> dict[str, Any]:
    host, port = endpoint()
    running = ping()
    info: dict[str, Any] = {"running": running, "host": host, "port": port, "exe": str(worker_exe()), "exe_found": worker_exe().exists()}
    if running:
        try:
            info["version"] = call("version", timeout=2)
        except (OSError, ValueError):
            pass
    return info


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "read":
        data, via = read_bytes(sys.argv[2])
        print(f"{len(data)} bytes via {via}")
    else:
        print(json.dumps(status(), ensure_ascii=False))
