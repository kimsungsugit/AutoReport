import io
import json
import zipfile
from datetime import datetime
from pathlib import Path

import pytest

from scripts import file_view


def _docx(text):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", "<w:document><w:body>" + "".join(f"<w:p><w:r><w:t>{t}</w:t></w:r></w:p>" for t in text.split("\n")) + "</w:body></w:document>")
    return buf.getvalue()


class Env:
    def __init__(self, tmp_path):
        self.jobs = []
        self.notes = []
        self.files = {}
        self.attach = {}
        self.posts = []
        self.tmp = tmp_path

    def sib(self, name):
        env = self
        if name == "app_data":
            class A:
                @staticmethod
                def folder_files(wait=False):
                    return [{"id": k, "path": v["path"], "folder": "문서", "size": 10, "modified": "2026-12-17T10:00:00"} for k, v in env.files.items() if not k.startswith("r-")]

                @staticmethod
                def registry_files():
                    return [{"id": k, "path": v["path"], "title": "기록부 문서"} for k, v in env.files.items() if k.startswith("r-")]
            return A
        if name == "mail_attach":
            class M:
                @staticmethod
                def get(rid):
                    return env.attach.get(rid)

                @staticmethod
                def text_of(rid):
                    return (env.attach.get(rid) or {}).get("_text", "")
            return M
        if name == "pc_files":
            class P:
                @staticmethod
                def read_bytes(path, limit=0):
                    data = env.files_by_path()[str(path)]
                    if limit and len(data) > limit:
                        raise ValueError("파일이 너무 큽니다")
                    return data, "worker"
            return P
        if name == "claude_jobs":
            class C:
                @staticmethod
                def enqueue(kind, key, payload, fallback_hours=6):
                    job = {"id": f"job{len(env.jobs)}", "kind": kind, "key": key, "payload": payload, "status": "pending"}
                    env.jobs.append(job)
                    return job

                @staticmethod
                def load():
                    return env.jobs
            return C
        if name == "prep_work":
            class W:
                @staticmethod
                def notify(title, message, buttons=None):
                    env.notes.append((title, message))
            return W
        import importlib
        return importlib.import_module("scripts." + name)

    def files_by_path(self):
        return {v["path"]: v["data"] for v in self.files.values()}


@pytest.fixture()
def env(monkeypatch, tmp_path):
    e = Env(tmp_path)
    monkeypatch.syspath_prepend(str(Path(file_view.__file__).parent))
    monkeypatch.setattr(file_view, "AI_DIR", tmp_path / "file_ai")
    monkeypatch.setattr(file_view, "INDEX_JSON", tmp_path / "file_ai" / "index.json")
    monkeypatch.setattr(file_view, "_sib", e.sib)
    return e


def test_summary_queued_for_claude_with_extracted_text(env):
    env.files["0123456789ab"] = {"path": "U:/연구소/사양서.docx", "data": _docx("GCPAS 통합 EOL 사양\n전압 12V, 납기 2027-01-15")}
    res = file_view.request_summary("0123456789ab")
    assert res["ok"] and res["status"] == "pending" and "Claude" in res["message"]
    job = env.jobs[0]
    assert job["kind"] == "file_summary" and job["payload"]["name"] == "사양서.docx"
    text = open(job["payload"]["text_file"], encoding="utf-8").read()
    assert "전압 12V" in text and "납기 2027-01-15" in text
    again = file_view.request_summary("0123456789ab")
    assert again["ok"] and "이미 맡겨" in again["message"] and len(env.jobs) == 1


def test_poll_marks_done_and_notifies_once(env):
    env.files["0123456789ab"] = {"path": "D:/a.txt", "data": "회의 결과: 1차 시험은 12월 말까지 끝낸다. 담당 김OO.".encode("utf-8")}
    file_view.request_summary("0123456789ab")
    out = env.jobs[0]["payload"]["out"]
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("# a.txt 요약\n\n## 한 줄 요약\n- 1차 시험을 12월 말까지 끝낸다.\n")
    sent = []
    assert file_view.poll(lambda t, m: sent.append((t, m))) == 1
    assert file_view.poll(lambda t, m: sent.append((t, m))) == 0
    assert len(sent) == 1 and "a.txt" in sent[0][1]
    items = [{"id": "0123456789ab"}, {"id": "ffffffffffff"}]
    file_view.annotate(items)
    assert items[0]["ai"]["status"] == "done" and "12월 말" in items[0]["ai"]["text"] and "ai" not in items[1]


def test_skipped_job_shows_failure(env):
    env.files["0123456789ab"] = {"path": "D:/b.txt", "data": ("내용 " * 30).encode("utf-8")}
    file_view.request_summary("0123456789ab")
    env.jobs[0].update(status="skipped", note="글자가 깨져 있음")
    file_view.poll(lambda t, m: None)
    items = [{"id": "0123456789ab"}]
    file_view.annotate(items)
    assert items[0]["ai"] == {"status": "failed", "at": items[0]["ai"]["at"], "error": "글자가 깨져 있음"}


def test_attachment_uses_saved_text_and_rejects_paths(env):
    env.attach["aaaaaaaaaaaa"] = {"id": "aaaaaaaaaaaa", "name": "견적서.pdf", "path": "C:/x/견적서.pdf", "_text": "견적 금액 1,200만 원, 유효기간 30일 " * 3}
    res = file_view.request_summary("a-aaaaaaaaaaaa")
    assert res["ok"] and env.jobs[0]["payload"]["fid"] == "a-aaaaaaaaaaaa"
    assert not file_view.request_summary("C:/Windows/system.ini")["ok"]
    assert not file_view.request_summary("bbbbbbbbbbbb")["ok"]


def test_empty_text_not_sent(env):
    env.files["0123456789ab"] = {"path": "D:/scan.txt", "data": b"   \n  "}
    res = file_view.request_summary("0123456789ab")
    assert not res["ok"] and "글자" in res["error"] and not env.jobs


def test_publish_view_text_and_image(env):
    env.files["0123456789ab"] = {"path": "D:/메모.txt", "data": "# 제목처럼 보이는 줄\n<script>alert(1)</script>\n둘째 줄".encode("utf-8")}
    env.files["r-img1"] = {"path": "D:/사진.png", "data": b"\x89PNG\r\n\x1a\n0000"}
    cfg = {"enabled": True}
    post = lambda cfg, path, body, timeout=0: env.posts.append((path, body)) or {"ok": True}
    res = file_view.publish_view("0123456789ab", cfg, post)
    assert res["ok"] and env.posts[0][0] == "/api/pc/doc" and env.posts[0][1]["key"] == "file/0123456789ab"
    page = env.posts[0][1]["html"]
    assert "둘째 줄" in page and "<script>" not in page and "글자만" in page
    assert file_view.publish_view("r-img1", cfg, post)["ok"]
    assert "data:image/png;base64," in env.posts[1][1]["html"]
    items = [{"id": "0123456789ab"}]
    file_view.annotate(items)
    assert items[0]["view"]


def test_publish_keeps_recent_only(env, monkeypatch):
    monkeypatch.setattr(file_view, "PUBLISH_KEEP", 2)
    post = lambda cfg, path, body, timeout=0: env.posts.append((path, body)) or {"ok": True}
    for i in range(3):
        fid = f"{i:012x}"
        env.files[fid] = {"path": f"D:/{i}.txt", "data": f"문서 {i}".encode("utf-8")}
        file_view.publish_view(fid, {}, post)
    keep = [b for p, b in env.posts if "keep_files" in b]
    assert keep and len(keep[-1]["keep_files"]) == 2 and "file/000000000000" not in keep[-1]["keep_files"]


def test_phone_requests(env):
    env.files["0123456789ab"] = {"path": "D:/c.txt", "data": ("요구사항 정리 문서입니다. " * 5).encode("utf-8")}
    post = lambda cfg, path, body, timeout=0: {"ok": True}
    assert file_view.handle_phone({"id": "0123456789ab", "act": "summary"}, {}, post)["ok"]
    assert file_view.handle_phone({"id": "0123456789ab", "act": "view"}, {}, post)["ok"]
    assert [t for t, _ in env.notes] == ["AI 요약 요청", "폰에서 볼 준비가 됐습니다"]
    assert not file_view.handle_hub({"id": "0123456789ab", "act": "view"})["ok"]


def test_next_run_text():
    assert file_view.next_run(datetime(2026, 12, 17, 15, 53)) == "오늘 17:40"
    assert file_view.next_run(datetime(2026, 12, 17, 18, 0)) == "내일 08:40"
    assert file_view.next_run(datetime(2026, 12, 18, 18, 0)) == "월요일 08:40"
