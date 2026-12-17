import json

import pytest

from scripts import dev_flow, hub_routes, portal_docs, prep_work


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(dev_flow, "DEV_DIR", tmp_path / "dev")
    monkeypatch.setattr(prep_work, "PREP_DIR", tmp_path / "prep")
    monkeypatch.setattr(prep_work, "QUEUE_JSON", tmp_path / "prep" / "queue.json")
    monkeypatch.setattr(portal_docs, "SENT_JSON", tmp_path / "docs_sent.json")
    monkeypatch.setattr(hub_routes, "render_prep_doc", lambda item_id, i: f"<html>draft {item_id} {i}</html>")
    pid = "0123456789ab"
    docs = tmp_path / "dev" / pid / "docs"
    docs.mkdir(parents=True)
    (tmp_path / "dev" / pid / "project.json").write_text(json.dumps({"id": pid, "name": "EOL 저장"}), encoding="utf-8")
    (docs / "프로그램계획서.html").write_text("<html>plan v1</html>", encoding="utf-8")
    (docs / "프로그램계획서.md").write_text("# plan", encoding="utf-8")
    (tmp_path / "prep").mkdir()
    prep_work.QUEUE_JSON.write_text(json.dumps({"items": [
        {"id": "aaaaaaaaaaaa", "kind": "dev_design", "status": "review", "files": [{"path": "SW설계문서.md"}, {"path": "plan.json"}]},
        {"id": "bbbbbbbbbbbb", "kind": "code", "status": "review", "files": [{"path": "files/a.py", "role": "code"}]},
        {"id": "cccccccccccc", "kind": "dev_req", "status": "preparing", "files": []},
    ]}), encoding="utf-8")
    calls = []

    def post(cfg, path, payload, timeout=20):
        calls.append(payload)
        return {"ok": True}
    return tmp_path, docs, calls, post


def test_collect_only_dev_docs_no_code(env):
    keys = [d["key"] for d in portal_docs.collect()]
    assert keys == ["dev/0123456789ab/프로그램계획서.html", "prep/aaaaaaaaaaaa/doc/0"]


def test_sync_uploads_changed_only_and_prunes(env):
    tmp, docs, calls, post = env
    assert portal_docs.sync({}, post) == {"uploaded": 2, "removed": 0}
    assert [c.get("key") for c in calls[:2]] == ["dev/0123456789ab/프로그램계획서.html", "prep/aaaaaaaaaaaa/doc/0"] and calls[2]["keep"]
    calls.clear()
    assert portal_docs.sync({}, post) == {"uploaded": 0, "removed": 0} and calls == []
    (docs / "프로그램계획서.html").write_text("<html>plan v2</html>", encoding="utf-8")
    prep_work.QUEUE_JSON.write_text(json.dumps({"items": []}), encoding="utf-8")
    assert portal_docs.sync({}, post) == {"uploaded": 1, "removed": 1}
    assert calls[0]["html"] == "<html>plan v2</html>" and calls[-1] == {"keep": ["dev/0123456789ab/프로그램계획서.html"]}


def test_sync_survives_network_error(env):
    def bad(cfg, path, payload, timeout=20):
        raise OSError("down")
    assert portal_docs.sync({}, bad)["uploaded"] == 0


def test_restart_stage_guards_pending(env, monkeypatch):
    tmp, docs, calls, post = env
    started = []
    project = {"id": "0123456789ab", "name": "EOL 저장", "stages": {"design": {"prep_id": "aaaaaaaaaaaa", "status": "preparing"}}}
    monkeypatch.setattr(dev_flow, "load", lambda pid: project)
    monkeypatch.setattr(dev_flow, "start_stage", lambda p, stage, comment="": started.append(stage) or {"id": "dddddddddddd"})
    res = dev_flow.restart_stage("0123456789ab", "design")
    assert not res["ok"] and "승인 대기" in res["error"] and not started
    assert dev_flow.restart_stage("0123456789ab", "manual", via="phone")["ok"] and started == ["manual"]
    with pytest.raises(ValueError):
        dev_flow.restart_stage("0123456789ab", "code")


def test_dev_ready_notification_has_button(env, monkeypatch):
    sent = []
    monkeypatch.setattr(prep_work, "notify", lambda title, msg, **kw: sent.append((title, msg, kw)))
    monkeypatch.setattr(dev_flow, "plan_preview", lambda item: {"tasks": [{}, {}, {}], "subtask_count": 5, "meetings": [{}, {}]})
    prep_work.QUEUE_JSON.write_text(json.dumps({"items": [
        {"id": "eeeeeeeeeeee", "kind": "dev_plan", "status": "review", "title": "EOL 저장 프로그램 계획서", "files": []},
        {"id": "ffffffffffff", "kind": "dev_design", "status": "review", "title": "EOL 저장 SW 설계문서", "files": []}]}), encoding="utf-8")
    assert prep_work.flush_notifications() == 2
    plan, design = sent
    assert "작업 3개, 부작업 5개" in plan[1] and "회의 2개" in plan[1] and plan[2]["buttons"][0]["data"] == "p:eeeeeeeeeeee:a"
    assert "코드 변경안" in design[1] and "문서로 보기" in design[1]
