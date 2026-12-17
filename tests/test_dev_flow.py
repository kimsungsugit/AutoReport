import json
import shutil
import subprocess
from pathlib import Path

import pytest

from scripts import dev_flow, doc_html, hub_routes, prep_work, svg_fig


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(prep_work, "PREP_DIR", tmp_path / "prep")
    monkeypatch.setattr(prep_work, "QUEUE_JSON", tmp_path / "prep" / "queue.json")
    monkeypatch.setattr(dev_flow, "DEV_DIR", tmp_path / "dev")
    sent, jobs = [], []
    monkeypatch.setattr(prep_work, "notify", lambda title, msg, **kw: sent.append((title, msg)))
    monkeypatch.setattr(prep_work, "_enqueue", lambda item, comment="": jobs.append((item["kind"], item["id"], comment)))
    repo = tmp_path / "repo"
    repo.mkdir()
    monkeypatch.setattr(dev_flow, "repo_choices", lambda: [{"name": "Tool", "path": str(repo)}])
    monkeypatch.setattr(dev_flow, "_project_key", lambda name: ("APPL", "yes"))

    class Registry:
        @staticmethod
        def register(*a, **k):
            return None
    real_sib = dev_flow._sib
    monkeypatch.setattr(dev_flow, "_sib", lambda name: Registry if name == "doc_registry" else real_sib(name))
    return {"sent": sent, "jobs": jobs, "repo": repo, "tmp": tmp_path}


def _stage_item(kind):
    return next(i for i in prep_work.load() if i["kind"] == kind and i["status"] == "preparing")


def _write(item, name, text):
    path = prep_work.item_dir(item) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text if isinstance(text, str) else json.dumps(text, ensure_ascii=False), encoding="utf-8")


def test_full_flow_req_plan_design_code_manual_slides(env, monkeypatch):
    with pytest.raises(ValueError):
        dev_flow.create("a/b", "요구사항")
    project = dev_flow.create("검사기 SW", "바코드를 읽고 결과를 저장한다", repo="Tool", start="2026-12-15")
    assert project["stage"] == "req" and project["repo"] == str(env["repo"])
    req = _stage_item("dev_req")
    src = json.loads((prep_work.item_dir(req) / "source.json").read_text(encoding="utf-8"))
    assert src["dev_id"] == project["id"] and src["inputs"][0].endswith("요구사항_원문.md")
    _write(req, "요구사항분석서.md", "# 검사기 SW 요구사항 분석서\n\n## 3. 기능 요구사항\n| ID | 요구사항 |\n|---|---|\n| FR-01 | 바코드 읽기 |\n")
    prep_work.ready(req["id"])
    res = prep_work.decide(req["id"], "approve")
    assert res["ok"] and "프로그램 계획서" in res["follow"]
    docs = dev_flow.project_dir(project["id"]) / "docs"
    assert (docs / "요구사항분석서.html").exists() and "<table>" in (docs / "요구사항분석서.html").read_text(encoding="utf-8")

    plan_item = _stage_item("dev_plan")
    plan = {"epics": {"NEW": "검사기 SW 개발"}, "tasks": [
        {"epic": "NEW", "summary": "바코드 모듈 구현", "description": "FR-01", "start": "2026-12-15", "end": "2026-12-19", "code": True, "subtasks": []},
        {"epic": "NEW", "summary": "시험 계획 작성", "description": "NFR", "start": "2026-12-16", "end": "2026-12-18", "code": False, "done": True,
         "subtasks": [{"summary": "시험 항목", "description": "", "start": "2026-12-16", "end": "2026-12-17"}]}]}
    _write(plan_item, "프로그램계획서.md", "# 검사기 SW 프로그램 계획서\n\n## 일정·WBS\n")
    _write(plan_item, "plan.json", plan)
    _write(plan_item, "meetings.json", [{"date": "2099-01-05", "time": "10:00", "title": "설계 검토", "minutes": 60}, {"date": "2000-01-01", "title": "옛날"}])
    prep_work.ready(plan_item["id"])
    preview = prep_work.listing()[0]["plan"]
    assert len(preview["tasks"]) == 2 and preview["subtask_count"] == 1 and preview["tasks"][0]["code"] is True
    assert preview["tasks"][1]["done"] is True and preview["tasks"][1]["subs"] == [{"summary": "시험 항목", "start": "2026-12-16", "end": "2026-12-17", "done": False}]
    assert not prep_work.decide(plan_item["id"], "approve")["ok"]

    class Provider:
        last_error = ""

        def create_issue(self, *a, **k):
            return "APPL-900"

        def complete_issue(self, key, note=""):
            registered.setdefault("closed", []).append(key)
            return True
    registered = {}

    def fake_register(plan_, provider, project_key, store=None, **k):
        registered["plan"] = plan_
        return [{"key": f"APPL-90{i + 1}", "summary": t["summary"], "kind": "작업", "start": t["start"], "end": t["end"]} for i, t in enumerate(plan_["tasks"])]
    import workflow.jira_plan_register as jpr
    monkeypatch.setattr(jpr, "register_plan", fake_register)
    visits = []

    class Chat:
        @staticmethod
        def visit_api(action, **payload):
            visits.append(payload["text"])
            return {"ok": True, "item": {"code": "ab12"}}
    real_sib = dev_flow._sib
    monkeypatch.setattr(dev_flow, "_sib", lambda name: Chat if name == "hub_chat" else real_sib(name))
    res = prep_work.decide(plan_item["id"], "approve", provider=Provider())
    assert res["ok"], res
    assert all(t["epic"] == "APPL-900" for t in registered["plan"]["tasks"])
    p = dev_flow.load(project["id"])
    assert p["epic_key"] == "APPL-900" and [j["key"] for j in p["jira"]] == ["APPL-901", "APPL-902"] and p["jira"][0]["code"] is True
    assert visits == ["회의: 1/5 10:00 검사기 SW 설계 검토 (60분)"] and [m["ok"] for m in p["meetings"]] == [True, False]
    assert "Jira 큰틀 APPL-900" in res["item"]["note"] and any("완료" in t for t, _ in env["sent"])
    assert registered["closed"] == ["APPL-902"] and "완료 처리 1건" in res["item"]["note"]

    design = _stage_item("dev_design")
    _write(design, "SW설계문서.md", "# 설계\n\n## 2. 소프트웨어 구성\n\n![그림 1 구성](images/fig01_architecture.svg)\n\n## 3. 모듈 설계\n- 바코드\n")
    fig = svg_fig.Fig(900, 200)
    fig.arrow([fig.box(20, 20, 200, 80, "앱").right, fig.box(300, 20, 200, 80, "엔진", kind="new").left], label="Start()")
    fig.save(prep_work.item_dir(design) / "images" / "fig01_architecture.svg")
    prep_work.ready(design["id"])
    assert [f["path"] for f in prep_work.get(design["id"])["files"]] == ["SW설계문서.md"]
    preview = hub_routes.render_prep_doc(design["id"], 0)
    assert '<figure class="doc-fig"><svg' in preview and "승인 전 미리보기" in preview and hub_routes.render_prep_doc(design["id"], 5) is None
    res = prep_work.decide(design["id"], "approve")
    built = next((env["tmp"] / "dev").rglob("SW설계문서.html"))
    assert (built.parent / "images" / "fig01_architecture.svg").is_file() and '<figure class="doc-fig"><svg' in built.read_text(encoding="utf-8")
    assert "코드 변경안 1건" in res["follow"]
    code = _stage_item("code")
    assert code["key"] == "APPL-901" and code["repo"] == str(env["repo"])
    (prep_work.item_dir(code) / "plan.md").write_text("# 계획만\n", encoding="utf-8")
    prep_work.ready(code["id"])
    res = prep_work.decide(code["id"], "approve")
    assert res["ok"] and "사용자 매뉴얼" in res["follow"]

    manual = _stage_item("dev_manual")
    _write(manual, "사용자매뉴얼.md", "# 매뉴얼\n\n## 설치\n1. 압축 풀기\n")
    prep_work.ready(manual["id"])
    assert "발표 HTML" in prep_work.decide(manual["id"], "approve")["follow"]
    slides = _stage_item("dev_slides")
    _write(slides, "발표자료.md", "# 검사기 SW\n결과 보고\n\n---\n## 목표\n- 바코드 읽기\n- 결과 저장\n노트: 짧게\n\n---\n## 일정\n| 단계 | 끝 |\n|---|---|\n| 설계 | 12/19 |\n")
    prep_work.ready(slides["id"])
    assert prep_work.decide(slides["id"], "approve")["follow"] == "모든 산출물 완료"
    assert (docs / "발표자료.html").read_text(encoding="utf-8").count('<section class="slide') == 3
    outline = json.loads((docs / "발표자료.json").read_text(encoding="utf-8"))
    assert outline[1]["title"] == "목표" and outline[1]["notes"] == "짧게" and outline[2]["table"][1] == ["설계", "12/19"]
    view = dev_flow.listing()[0]
    assert view["stage"] == "done" and [s["status"] for s in view["steps"]] == ["approved"] * 6 and len(view["files"]) == 5


def test_change_request_updates_req_and_requeues(env, monkeypatch):
    project = dev_flow.create("변경 시험", "처음 요구사항입니다")
    p = dev_flow.load(project["id"])
    p["jira"] = [{"key": "APPL-1", "summary": "구현", "code": True}]
    p["repo"] = str(env["repo"])
    dev_flow.save(p)
    out = dev_flow.request_change(project["id"], "결과를 CSV 로도 저장")
    item = next(i for i in prep_work.load() if i["id"] == out["prep_id"])
    assert item["kind"] == "dev_change" and (dev_flow.project_dir(project["id"]) / "input" / "변경요청_01.md").exists()
    _write(item, "변경영향분석.md", "# 영향\n")
    _write(item, "요구사항분석서.md", "# 요구사항 분석서 2판\n")
    _write(item, "plan_delta.json", {"tasks": [], "date_changes": [{"key": "APPL-1", "start": "2026-12-15", "end": "2026-12-30", "reason": "CSV"}],
                                     "code": ["APPL-1"], "docs": ["manual"]})
    changes = []
    from scripts import hub_routes
    monkeypatch.setattr(hub_routes, "create_change", lambda body: changes.append(body) or body)
    prep_work.ready(item["id"])
    res = prep_work.decide(item["id"], "approve")
    p = dev_flow.load(project["id"])
    assert p["req_version"] == 2 and p["changes"][0]["status"] == "approved"
    assert changes and changes[0]["key"] == "APPL-1" and changes[0]["type"] == "dates"
    kinds = sorted(i["kind"] for i in prep_work.load() if i["status"] == "preparing")
    assert kinds == ["code", "dev_manual", "dev_req"] and "요구사항 2판" in res["follow"]


@pytest.mark.skipif(shutil.which("git") is None, reason="git 없음")
def test_init_repo_makes_first_commit(tmp_path):
    path = dev_flow.init_repo(tmp_path / "새도구")
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=path, capture_output=True, text=True)
    assert head.returncode == 0 and (Path(path) / ".gitignore").exists()
    with pytest.raises(ValueError):
        dev_flow.init_repo(Path(path))


def test_doc_html_render():
    md = "# 제목\n\n## 개요\n**굵게** 와 `code`\n\n### 세부\n- 하나\n  - 둘\n1. 첫째\n\n| A | B |\n|---|---|\n| 1 | <b>x</b> |\n\n```\nprint(1)\n```\n> 인용\n"
    page = doc_html.render_doc("제목", md, "1판")
    assert "<nav class=\"doc-toc\"" in page and 'href="#개요"' in page and "<strong>굵게</strong>" in page and "&lt;b&gt;x&lt;/b&gt;" in page
    assert "<pre><code>print(1)</code></pre>" in page and "<blockquote>인용</blockquote>" in page and page.count("<h1>") == 1
    assert doc_html.split_slides("# a\n---\n## b\n---\n") == ["# a", "## b"]


def test_doc_figures_inline_and_safe(tmp_path):
    (tmp_path / "images").mkdir()
    (tmp_path / "images" / "a.png").write_bytes(b"\x89PNG\r\n\x1a\nfake")
    (tmp_path / "images" / "bad.svg").write_text('<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg" onload="x()"><script>alert(1)</script>'
                                                 '<a href="javascript:y()"><rect/></a></svg>', encoding="utf-8")
    (tmp_path.parent / "secret.svg").write_text("<svg>TOPSECRET</svg>", encoding="utf-8")
    md = ("<!-- 지침: 지운다 -->\n## 그림\n![그림 1 사진](images/a.png)\n![그림 2 나쁜](images/bad.svg)\n![밖](../secret.svg)\n"
          "![없음](images/none.svg)\n```html\n<!-- 코드 주석은 둔다 -->\n```\n문장 ![인라인](images/a.png) 은 그대로\n")
    page = doc_html.render_doc("시험", md, "", tmp_path)
    assert "지침" not in page and "&lt;!-- 코드 주석은 둔다 --&gt;" in page
    assert 'src="data:image/png;base64,' in page and "<figcaption>그림 1 사진</figcaption>" in page
    assert "alert(1)" not in page and "onload" not in page and "javascript:" not in page and 'aria-label="그림 2 나쁜"' in page
    assert "TOPSECRET" not in page and page.count("그림 파일 없음") == 2
    assert doc_html.render_doc("시험", "![그림](images/a.png)").count("그림 파일 없음") == 1


def test_sw_design_template_shape():
    text = (Path(__file__).resolve().parents[1] / "scripts" / "templates" / "sw_design_template.md").read_text(encoding="utf-8")
    heads = [l for l in text.splitlines() if l.startswith("## ")]
    assert [h.split(" ", 2)[1] for h in heads[:16]] == [f"{n}." for n in range(1, 17)] and heads[-1] == "## 변경 이력"
    assert "<!--" not in doc_html.render_doc("양식", text) and text.count("![그림") >= 5
    svg = svg_fig.Fig(900, 100)
    svg.box(10, 10, 100, 50, "A & B")
    assert svg.svg().startswith("<svg") and "A &amp; B" in svg.svg() and 'marker id="ah-red"' in svg.svg()
