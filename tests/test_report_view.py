import json
import subprocess
from datetime import date
from pathlib import Path

from scripts import hub_routes, report_view

TODAY = date(2026, 12, 11)


def _commit(repo: Path, rel: str, text: str, when: str, msg: str) -> None:
    target = repo / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    env = {"GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when}
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", msg],
                   check=True, env={**__import__("os").environ, **env})


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    _commit(repo, "src/core/a.py", "a\n", "2026-12-04T10:00:00", "APPL-1 지난주 작업")
    _commit(repo, "src/core/a.py", "a\nb\n", "2026-12-09T10:00:00", "APPL-1 코어 수정")
    _commit(repo, "docs/x.md", "doc\n", "2026-12-11T09:00:00", "문서 정리 APPL-2")
    (repo / "new.txt").write_text("dirty", encoding="utf-8")
    return repo


def test_period_ranges_compare_same_length():
    assert report_view.period_range("week", TODAY) == (date(2026, 12, 7), TODAY, date(2026, 11, 30), date(2026, 12, 4))
    assert report_view.period_range("month", TODAY)[2:] == (date(2026, 11, 1), date(2026, 11, 11))
    assert report_view.period_range("day", TODAY)[2:] == (date(2026, 12, 10), date(2026, 12, 10))


def test_build_report_from_git(tmp_path, monkeypatch):
    monkeypatch.setattr(report_view, "TASKS_JSON", tmp_path / "tasks.json")
    monkeypatch.setattr(report_view, "PROGRESS_JSON", tmp_path / "progress.json")
    (tmp_path / "tasks.json").write_text(json.dumps({"items": [
        {"key": "APPL-1", "type": "task", "status": "in_progress", "project": "Repo", "end": "2026-12-01", "summary": "코어"},
        {"key": "APPL-9", "type": "task", "status": "done", "project": "Repo", "end": "2026-12-01"},
    ]}), encoding="utf-8")
    repo = _repo(tmp_path)
    projects = [{"name": "Repo", "path": str(repo)}, {"name": "Quiet", "path": str(tmp_path / "none"), "report": False},
                {"name": "Off", "path": str(repo), "enabled": False}]
    data = report_view.build("week", TODAY, projects)
    assert [p["name"] for p in data["projects"]] == ["Repo"] and data["skipped"] == [{"name": "Quiet", "profile": ""}]
    repo_row = data["projects"][0]
    cur = repo_row["current"]
    assert cur["commits"] == 2 and cur["files"] == 2 and cur["added"] == 2 and repo_row["previous_commits"] == 1
    assert {a["name"] for a in cur["areas"]} == {"src/core", "docs"} and set(cur["keys"]) == {"APPL-1", "APPL-2"}
    assert repo_row["dirty"] == 1 and repo_row["last_commit"] == "2026-12-11" and len(repo_row["history"]) == 30
    assert repo_row["jira_open"] == 1 and repo_row["jira_late"] == 1 and repo_row["jira"][0]["key"] == "APPL-1"
    assert data["total"]["commits"] == 2 and data["dirty_projects"] == 1 and data["active_projects"] == 1


def test_set_report_flag_roundtrip(tmp_path):
    cfg = tmp_path / "startup_projects.json"
    cfg.write_text(json.dumps({"projects": [{"name": "A", "path": "x", "enabled": True}]}), encoding="utf-8")
    assert report_view.set_report("A", False, cfg) == {"name": "A", "report": False}
    assert json.loads(cfg.read_text(encoding="utf-8"))["projects"][0]["report"] is False
    report_view.set_report("A", True, cfg)
    assert "report" not in json.loads(cfg.read_text(encoding="utf-8"))["projects"][0]
    try:
        report_view.set_report("없음", True, cfg)
    except KeyError:
        pass
    else:
        raise AssertionError("unknown project must fail")


def test_report_and_hub_pages_have_theme_toggle():
    report = report_view.render_report_html()
    hub = hub_routes.render_hub_html()
    for html in (report, hub):
        assert "data-theme-toggle" in html and "opsTheme" in html and "<!--THEME_BUTTON-->" not in html
    assert 'href="/hub/report"' in hub and "/portfolio" not in hub and "LLM 오늘', pct" not in hub
    assert "리포트에 넣기" in report and 'data-period="month"' in report
    assert "style=" not in report.split("</style>", 1)[1] and "style=" not in hub.split("</style>", 1)[1]


def test_report_routes_answer(monkeypatch):
    from urllib.parse import urlparse

    monkeypatch.setattr(report_view, "cached", lambda period, force=False: {"period": period, "force": force})
    sent = {}

    class Handler:
        def send_response(self, code): sent["status"] = code
        def send_header(self, *a): pass
        def end_headers(self): pass

        class wfile:
            @staticmethod
            def write(body): sent["len"] = len(body)

    class Ctx:
        def json_response(self, handler, data, code=200): sent["json"] = (code, data)
        def csrf_script(self): return ""

    assert hub_routes.handle_get(Handler(), urlparse("/api/report?period=month&force=1"), Ctx())
    assert sent["json"] == (200, {"period": "month", "force": True})
    assert hub_routes.handle_get(Handler(), urlparse("/hub/report"), Ctx()) and sent["status"] == 200 and sent["len"] > 1000
    assert hub_routes.handle_get(Handler(), urlparse("/api/leave?year=2026"), Ctx())
