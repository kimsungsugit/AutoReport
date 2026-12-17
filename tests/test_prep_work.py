import hashlib
import json
import shutil
import subprocess
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from scripts import prep_work


@pytest.fixture
def prep(tmp_path, monkeypatch):
    monkeypatch.setattr(prep_work, "PREP_DIR", tmp_path / "prep")
    monkeypatch.setattr(prep_work, "QUEUE_JSON", tmp_path / "prep" / "queue.json")
    sent, jobs = [], []
    monkeypatch.setattr(prep_work, "notify", lambda title, msg, **kw: sent.append((title, msg)))
    monkeypatch.setattr(prep_work, "_enqueue", lambda item, comment="": jobs.append((item["kind"], item["id"], comment)))
    return {"sent": sent, "jobs": jobs, "tmp": tmp_path}


def test_create_is_unique_and_queues_claude(prep):
    a = prep_work.create("mail_reply", "mk1", "RE: 자료 요청", {"subject": "자료 요청"})
    assert a and a["status"] == "preparing" and (prep_work.item_dir(a) / "source.json").exists()
    assert prep_work.create("mail_reply", "mk1", "RE: 자료 요청", {}) is None
    assert prep["jobs"] == [("mail_reply", a["id"], "")]


def test_ready_collects_reply_and_attachments_then_approve_notifies(prep):
    item = prep_work.create("mail_reply", "mk2", "RE: 일정표 요청", {"subject": "일정표 요청"})
    folder = prep_work.item_dir(item)
    (folder / "reply.md").write_text("# RE: 일정표 요청\n받는 사람: 홍길동\n\n안녕하세요.\n첨부: attach-일정표.md\n", encoding="utf-8")
    (folder / "attach-일정표.md").write_text("# 12월 일정표\n| 날짜 | 일 |\n", encoding="utf-8")
    ready = prep_work.ready(item["id"], "회신과 일정표")
    assert ready["status"] == "review" and [f["role"] for f in ready["files"]] == ["reply", "attachment"]
    assert prep["sent"] == [] and prep_work.flush_notifications() == 1 and prep["sent"][-1][0].startswith("승인 요청")
    assert prep_work.flush_notifications() == 0
    view = prep_work.listing()[0]
    assert view["files"][0]["text"].startswith("# RE:") and view["status_label"] == "승인 대기"
    with pytest.raises(ValueError):
        prep_work.decide(item["id"], "send")
    done = prep_work.decide(item["id"], "approve", via="phone")
    assert done["ok"] and done["item"]["status"] == "approved" and done["item"]["decided_via"] == "phone"
    assert prep["sent"][-1][0].startswith("완료") and "직접 보내세요" in prep["sent"][-1][1]
    with pytest.raises(ValueError):
        prep_work.decide(item["id"], "approve")


def test_ready_without_files_refused_and_redo_requeues_with_comment(prep):
    item = prep_work.create("doc", "APPL-1", "APPL-1 결과 보고서", {"key": "APPL-1"})
    with pytest.raises(ValueError):
        prep_work.ready(item["id"])
    (prep_work.item_dir(item) / "APPL-1.md").write_text("# 결과 보고서\n", encoding="utf-8")
    prep_work.ready(item["id"])
    res = prep_work.decide(item["id"], "redo", comment="표를 줄여 줘")
    assert res["item"]["status"] == "preparing" and res["item"]["files"] == [] and prep["jobs"][-1] == ("doc", item["id"], "표를 줄여 줘")
    assert prep_work.skip(item["id"], "필요 없음")["status"] == "dismissed"


def test_scan_picks_mail_doc_meeting_code(prep, monkeypatch, tmp_path):
    monkeypatch.setenv("PREP_MAIL_REPLY_AUTO", "1")
    today = date(2026, 12, 14)
    repo = tmp_path / "repo"
    repo.mkdir()
    tasks = {"items": [
        {"key": "APPL-1", "type": "task", "status": "pending", "summary": "결과 보고서 작성", "start": "2026-12-10", "end": "2026-12-18", "project": "P"},
        {"key": "APPL-2", "type": "task", "status": "pending", "summary": "로그 파서 기능 구현", "start": "2026-12-16", "end": "2026-12-30", "project": "P"},
        {"key": "APPL-3", "type": "task", "status": "pending", "summary": "API 연동", "start": "2027-01-20", "end": "2027-02-01", "project": "P"},
        {"key": "APPL-4", "type": "task", "status": "done", "summary": "버그 수정", "start": "2026-12-01", "end": "2026-12-05", "project": "P"},
    ]}
    (tmp_path / "tasks.json").write_text(json.dumps(tasks, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(prep_work, "TASKS_JSON", tmp_path / "tasks.json")
    monkeypatch.setattr(prep_work, "projects", lambda: {"P": str(repo)})

    class MailReq:
        @staticmethod
        def load():
            return [{"id": "aaaaaaaaaaaa", "mail_key": "m1", "status": "pending", "subject": "자료 요청", "created_at": "2026-12-13T10:00:00"},
                    {"id": "bbbbbbbbbbbb", "mail_key": "m2", "status": "dismissed", "subject": "광고", "created_at": "2026-12-13T10:00:00"},
                    {"id": "cccccccccccc", "mail_key": "m3", "status": "pending", "subject": "옛 요청", "created_at": "2026-11-01T10:00:00"}]

        @staticmethod
        def body_path(rid):
            return tmp_path / f"{rid}.txt"

    from scripts import doc_drafts
    monkeypatch.setattr(doc_drafts, "DRAFTS_DIR", tmp_path / "drafts")
    real_sib = prep_work._sib
    monkeypatch.setattr(prep_work, "_sib", lambda name: MailReq if name == "mail_requests" else doc_drafts if name == "doc_drafts" else real_sib(name))
    soon = (datetime.now() + timedelta(hours=20)).isoformat()
    visits = [{"id": "v-1", "kind": "meeting", "name": "주간 회의", "start": soon, "end": soon, "place": ""},
              {"id": "v-2", "kind": "appt", "name": "저녁 약속", "start": soon, "end": soon, "place": ""}]
    made = prep_work.scan(today, visits=visits)
    items = prep_work.load()
    assert len(made["mail_reply"]) == 1 and len(made["doc"]) == 2 and len(made["code"]) == 1
    kinds = sorted((i["kind"], i["key"]) for i in items)
    assert kinds == [("code", "APPL-2"), ("doc", "APPL-1"), ("doc", "v-1"), ("mail_reply", "m1")]
    assert next(i for i in items if i["kind"] == "code")["repo"] == str(repo)
    assert prep_work.scan(today, visits=visits) == {"mail_reply": [], "doc": [], "code": []}


@pytest.mark.skipif(shutil.which("git") is None, reason="git 없음")
def test_code_approve_commits_to_prep_branch_without_touching_worktree(prep, tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    run = lambda *a: subprocess.run(["git", *a], cwd=repo, check=True, capture_output=True)
    run("init", "-q", "-b", "main")
    run("config", "user.email", "t@t")
    run("config", "user.name", "t")
    (repo / "app.py").write_text("print('old')\n", encoding="utf-8")
    run("add", ".")
    run("commit", "-qm", "init")
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True).stdout.strip()
    item = prep_work.create("code", "APPL-2", "APPL-2 로그 파서 기능 구현", {"repo": str(repo)}, repo=str(repo))
    folder = prep_work.item_dir(item)
    (folder / "files" / "lib").mkdir(parents=True)
    (folder / "files" / "app.py").write_text("print('new')\n", encoding="utf-8")
    (folder / "files" / "lib" / "parser.py").write_text("def parse(x):\n    return x\n", encoding="utf-8")
    (folder / "plan.md").write_text("# 로그 파서\n", encoding="utf-8")
    base = hashlib.sha1((repo / "app.py").read_bytes()).hexdigest()
    (folder / "manifest.json").write_text(json.dumps({"files": [{"path": "app.py", "base_sha1": base}, {"path": "lib/parser.py", "base_sha1": None},
                                                               {"path": "../evil.py", "base_sha1": None}]}), encoding="utf-8")
    ready = prep_work.ready(item["id"])
    assert [f["role"] for f in ready["files"]] == ["plan", "code", "code"]
    diff = prep_work.listing()[0]["files"][1]["text"]
    assert "-print('old')" in diff and "+print('new')" in diff
    res = prep_work.decide(item["id"], "approve")
    assert res["ok"] and res["item"]["branch"] == "prep/APPL-2"
    assert (repo / "app.py").read_text(encoding="utf-8") == "print('old')\n" and not (repo / "lib").exists()
    assert subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True).stdout.strip() == head
    shown = subprocess.run(["git", "show", "prep/APPL-2:app.py"], cwd=repo, capture_output=True, text=True).stdout
    assert shown == "print('new')\n"
    assert "parse" in subprocess.run(["git", "show", "prep/APPL-2:lib/parser.py"], cwd=repo, capture_output=True, text=True).stdout


@pytest.mark.skipif(shutil.which("git") is None, reason="git 없음")
def test_code_approve_refuses_when_file_changed(prep, tmp_path):
    repo = tmp_path / "repo2"
    repo.mkdir()
    run = lambda *a: subprocess.run(["git", *a], cwd=repo, check=True, capture_output=True)
    run("init", "-q", "-b", "main")
    run("config", "user.email", "t@t")
    run("config", "user.name", "t")
    (repo / "a.txt").write_text("1\n", encoding="utf-8")
    run("add", ".")
    run("commit", "-qm", "init")
    item = prep_work.create("code", "APPL-5", "APPL-5 수정", {}, repo=str(repo))
    folder = prep_work.item_dir(item)
    (folder / "files").mkdir()
    (folder / "files" / "a.txt").write_text("2\n", encoding="utf-8")
    (folder / "manifest.json").write_text(json.dumps({"files": [{"path": "a.txt", "base_sha1": "0" * 40}]}), encoding="utf-8")
    prep_work.ready(item["id"])
    res = prep_work.decide(item["id"], "approve")
    assert not res["ok"] and "바뀌었습니다" in res["error"] and res["item"]["status"] == "review"


def test_is_code_task_excludes_docs():
    assert prep_work.is_code_task({"type": "task", "status": "pending", "summary": "SW 기능 구현과 실장비 연동"})
    assert not prep_work.is_code_task({"type": "task", "status": "pending", "summary": "사용자 매뉴얼 개정"})
    assert not prep_work.is_code_task({"type": "epic", "status": "pending", "summary": "기능 구현"})


def test_claude_fallbacks_for_prep(prep, monkeypatch, tmp_path):
    from scripts import claude_jobs
    monkeypatch.setattr(claude_jobs, "JOBS_DIR", tmp_path / "jobs")
    monkeypatch.setattr(claude_jobs, "QUEUE_JSON", tmp_path / "jobs" / "queue.json")
    monkeypatch.setenv("AUTOREPORT_AI_MODE", "summary")
    item = prep_work.create("mail_reply", "mk9", "RE: 견적 문의", {"subject": "견적 문의", "sender": "홍길동 <h@x>", "due": "2026-12-18"})
    folder = prep_work.item_dir(item)
    j1 = claude_jobs.enqueue("prep_mail_reply", item["id"], {"id": item["id"], "dir": str(folder), "source": str(folder / "source.json")}, fallback_hours=0)
    code = prep_work.create("code", "APPL-7", "APPL-7 기능", {}, repo="")
    j2 = claude_jobs.enqueue("prep_code", code["id"], {"id": code["id"], "dir": str(prep_work.item_dir(code))}, fallback_hours=0)
    monkeypatch.setattr(claude_jobs, "_sib", lambda name: prep_work if name == "prep_work" else __import__(f"scripts.{name}", fromlist=["x"]))
    done = claude_jobs.run_fallback()
    assert j1["id"] in done and j2["id"] not in done
    reply = (folder / "reply.md").read_text(encoding="utf-8")
    assert reply.startswith("# RE: 견적 문의") and "홍길동님" in reply and "2026-12-18" in reply
    assert prep_work.get(item["id"])["status"] == "review"
    deferred = next(j for j in claude_jobs.load() if j["id"] == j2["id"])
    assert deferred["status"] == "pending" and deferred["fallback_at"] > datetime.now().isoformat()


def test_mail_request_body_kept_locally(monkeypatch, tmp_path):
    from scripts import mail_requests
    monkeypatch.setattr(mail_requests, "REQ_DIR", tmp_path)
    monkeypatch.setattr(mail_requests, "QUEUE_JSON", tmp_path / "queue.json")
    monkeypatch.setattr(mail_requests, "BODIES_DIR", tmp_path / "bodies")
    item = mail_requests.add({"subject": "자료 요청드립니다", "sender": "a", "body": "본문" * 3000, "excerpt": "본문"})
    path = mail_requests.body_path(item["id"])
    assert path.exists() and len(path.read_text(encoding="utf-8")) == 4000 and "body" not in item
    assert mail_requests.body_path("../../x").name == ".txt" or "/" not in mail_requests.body_path("../../x").name
