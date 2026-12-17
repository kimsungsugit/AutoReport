import base64
import json
import socketserver
import threading

import pytest

from scripts import pc_files


class _Worker(socketserver.StreamRequestHandler):
    files: dict = {}

    def handle(self):
        req = json.loads(self.rfile.readline().decode("utf-8"))
        op, args = req["op"], req.get("args") or {}
        if op == "ping":
            resp = {"id": req["id"], "ok": True, "result": "pong"}
        elif op == "version":
            resp = {"id": req["id"], "ok": True, "result": "1.2"}
        elif op == "read_bytes":
            data = self.files.get(args["path"])
            if data is None:
                resp = {"id": req["id"], "ok": False, "error": "FileNotFoundError: 없음"}
            else:
                off, n = int(args.get("offset", 0)), int(args.get("length") or len(data))
                chunk = data[off:off + n]
                resp = {"id": req["id"], "ok": True, "result": {"data": base64.b64encode(chunk).decode(), "size": len(data), "eof": off + len(chunk) >= len(data)}}
        else:
            resp = {"id": req["id"], "ok": False, "error": "unknown op"}
        self.wfile.write((json.dumps(resp) + "\n").encode("utf-8"))


@pytest.fixture()
def worker(monkeypatch, tmp_path):
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _Worker)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("CLOUDIUM_WORKER_PORT", str(srv.server_address[1]))
    monkeypatch.setattr(pc_files, "CHUNK", 5)
    yield _Worker
    srv.shutdown()
    srv.server_close()


def test_reads_through_worker_in_chunks(worker, tmp_path):
    secret = tmp_path / "보안문서.xlsx"
    secret.write_bytes(b"ENCRYPTED-ON-DISK")
    worker.files = {str(secret): b"PK\x03\x04 decrypted content"}
    data, via = pc_files.read_bytes(secret)
    assert via == "worker" and data == b"PK\x03\x04 decrypted content"
    assert pc_files.status()["running"] and pc_files.status()["version"] == "1.2"


def test_missing_file_is_not_hidden(worker, tmp_path):
    worker.files = {}
    with pytest.raises(FileNotFoundError):
        pc_files.read_bytes(tmp_path / "없는파일.docx")


def test_too_big_refused(worker, tmp_path):
    p = tmp_path / "big.bin"
    worker.files = {str(p): b"x" * 40}
    with pytest.raises(ValueError):
        pc_files.read_bytes(p, limit=12)


def test_direct_read_when_no_worker(monkeypatch, tmp_path):
    monkeypatch.setenv("CLOUDIUM_WORKER_PORT", "1")
    monkeypatch.setenv("CLOUDIUM_WORKER_EXE", str(tmp_path / "none.exe"))
    p = tmp_path / "plain.txt"
    p.write_text("평문", encoding="utf-8")
    data, via = pc_files.read_bytes(p)
    assert via == "direct" and data.decode("utf-8") == "평문"
    assert pc_files.ensure()["running"] is False


def test_port_from_release_env(monkeypatch, tmp_path):
    monkeypatch.delenv("CLOUDIUM_WORKER_PORT", raising=False)
    (tmp_path / ".env").write_text("# x\nCLOUDIUM_WORKER_PORT=8766\n", encoding="utf-8")
    monkeypatch.setattr(pc_files, "RELEASE_ROOT", tmp_path)
    assert pc_files.endpoint() == ("127.0.0.1", 8766)
