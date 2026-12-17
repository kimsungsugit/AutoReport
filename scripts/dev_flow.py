"""새 개발 흐름: 요구사항 분석 → 프로그램 계획서(승인하면 Jira 등록·회의 예약) → SW 설계문서 → 코드 변경안 → 사용자 매뉴얼 → 발표 HTML.

- 단계마다 Claude 예약 작업이 초안을 쓰고(prep_work 의 dev_* 종류), 사람이 킴스 허브 준비함에서 최종 완료 승인해야 다음 단계로 간다.
- 계획서 승인 = Jira 등록 확인: 큰틀(에픽) 1개를 만들고 workflow.jira_plan_register 로 작업·부작업을 만든 뒤
  계획서의 검토 회의를 회의 일정(카카오톡 캘린더·녹음 알림)으로 잡는다. Jira 작업 기간은 기존 동기화로 Google 캘린더에 뜬다.
- 요구사항 변경: 변경 영향 분석과 새 요구사항 분석서를 승인하면 새 작업은 Jira 에 더하고, 날짜 변경은 Jira 변경 승인 대기로,
  영향받는 코드·문서는 다시 준비한다.
- 승인된 문서는 reports/dev/<id>/docs/ 에 버전별로 두고 HTML(문서는 A4, 발표는 16:9 + PPT 옮기기용 JSON)로 만든다.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent
for p in (SCRIPTS_DIR, REPO_ROOT):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

DEV_DIR = REPO_ROOT / "reports" / "dev"
NEW_REPO_BASE = Path(os.environ.get("DEV_NEW_REPO_BASE") or "D:/Project")
STAGES = ["req", "plan", "design", "code", "manual", "slides"]
LABEL = {"req": "요구사항 분석서", "plan": "프로그램 계획서", "design": "SW 설계문서", "code": "코드 변경안", "manual": "사용자 매뉴얼",
         "slides": "발표 HTML", "change": "요구사항 변경"}
DOC_FILE = {"req": "요구사항분석서", "plan": "프로그램계획서", "design": "SW설계문서", "manual": "사용자매뉴얼", "slides": "발표자료"}
NEXT = {"req": "plan", "plan": "design", "design": "code", "code": "manual", "manual": "slides", "slides": ""}
NAME_RE = re.compile(r"^[^\\/:*?\"<>|\r\n]{1,60}$")
_lock = threading.Lock()


def _sib(name: str):
    module = sys.modules.get(f"scripts.{name}") or sys.modules.get(name)
    if module is not None:
        return module
    import importlib

    return importlib.import_module(f"scripts.{name}" if __package__ == "scripts" else name)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def project_dir(pid: str) -> Path:
    return DEV_DIR / re.sub(r"[^0-9a-f]", "", pid)[:12]


def load(pid: str) -> dict[str, Any] | None:
    try:
        return json.loads((project_dir(pid) / "project.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def save(project: dict[str, Any]) -> None:
    folder = project_dir(project["id"])
    folder.mkdir(parents=True, exist_ok=True)
    project["updated_at"] = _now()
    tmp = folder / "project.tmp"
    tmp.write_text(json.dumps(project, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, folder / "project.json")


def projects() -> list[dict[str, Any]]:
    out = []
    if DEV_DIR.exists():
        for d in sorted(DEV_DIR.iterdir()):
            p = load(d.name) if d.is_dir() else None
            if p:
                out.append(p)
    out.sort(key=lambda p: p.get("updated_at", ""), reverse=True)
    return out


def repo_choices() -> list[dict[str, str]]:
    return [{"name": n, "path": path} for n, path in _sib("prep_work").projects().items()]


def _project_key(repo_name: str) -> tuple[str, str]:
    try:
        data = json.loads(_sib("prep_work").PROJECTS_JSON.read_text(encoding="utf-8"))
        rows = data.get("projects", data) if isinstance(data, dict) else data
        for p in rows:
            if p.get("name") == repo_name:
                jira = p.get("jira") or {}
                return str(jira.get("project_key") or "APPL"), str(jira.get("report_required") or "yes")
    except Exception:
        pass
    return os.environ.get("DEV_JIRA_PROJECT", "APPL"), "yes"


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    kwargs: dict[str, Any] = {"cwd": str(repo), "capture_output": True, "text": True}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(["git", "-c", f"safe.directory={repo}", *args], **kwargs, timeout=60)


def init_repo(folder: Path) -> str:
    """새 폴더를 git 저장소로 시작한다 (첫 커밋이 있어야 코드 변경안을 브랜치에 넣을 수 있다)."""
    if folder.exists() and any(folder.iterdir()):
        raise ValueError(f"{folder} 폴더가 이미 있고 비어 있지 않습니다")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / ".gitignore").write_text("__pycache__/\n*.pyc\n.venv/\nbuild/\ndist/\n", encoding="utf-8")
    if _git(folder, "init", "-q", "-b", "main").returncode != 0 and _git(folder, "init", "-q").returncode != 0:
        raise RuntimeError("git init 실패")
    _git(folder, "add", ".gitignore")
    res = _git(folder, "commit", "-qm", "init (킴스 허브 새 개발)")
    if res.returncode != 0:
        res = _git(folder, "-c", "user.name=kims-hub", "-c", "user.email=kims-hub@localhost", "commit", "-qm", "init (킴스 허브 새 개발)")
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip()[:200] or "첫 커밋 실패")
    return str(folder)


def create(name: str, requirements: str, *, repo: str = "", new_folder: str = "", start: str = "", file_path: str = "",
           meeting_time: str = "14:00", via: str = "hub") -> dict[str, Any]:
    name = str(name or "").strip()
    if not NAME_RE.match(name):
        raise ValueError("개발 이름을 1~60자로 적어 주세요 (\\ / : * ? \" < > | 는 못 씀)")
    requirements = str(requirements or "").strip()
    src_file = Path(file_path) if file_path else None
    if not requirements and not (src_file and src_file.is_file()):
        raise ValueError("요구사항을 붙여 넣거나 파일을 골라 주세요")
    start = start if re.fullmatch(r"\d{4}-\d{2}-\d{2}", start or "") else date.today().isoformat()
    meeting_time = meeting_time if re.fullmatch(r"\d{2}:\d{2}", meeting_time or "") else "14:00"
    choices = {c["name"]: c["path"] for c in repo_choices()}
    repo_name, repo_path, repo_new = "", "", False
    if new_folder:
        folder_name = str(new_folder).strip()
        if not NAME_RE.match(folder_name) or folder_name in (".", ".."):
            raise ValueError("새 폴더 이름이 올바르지 않습니다")
        repo_path, repo_name, repo_new = init_repo(NEW_REPO_BASE / folder_name), folder_name, True
    elif repo:
        if repo not in choices:
            raise ValueError("고를 수 있는 저장소가 아닙니다")
        repo_name, repo_path = repo, choices[repo]
    project_key, report_required = _project_key(repo_name)
    pid = secrets.token_hex(6)
    folder = project_dir(pid)
    (folder / "input").mkdir(parents=True, exist_ok=True)
    if requirements:
        (folder / "input" / "요구사항_원문.md").write_text(f"# {name} 요구사항 (원문)\n\n{requirements}\n", encoding="utf-8")
    if src_file and src_file.is_file():
        shutil.copy2(src_file, folder / "input" / src_file.name)
    project = {"id": pid, "name": name, "repo": repo_path, "repo_name": repo_name, "repo_new": repo_new, "project_key": project_key,
               "report_required": report_required, "start": start, "meeting_time": meeting_time, "stage": "req", "req_version": 1,
               "epic_key": "", "jira": [], "meetings": [], "stages": {}, "changes": [], "code_items": [], "created_at": _now(), "via": via}
    save(project)
    start_stage(project, "req")
    return load(pid) or project


def _inputs(project: dict[str, Any]) -> list[str]:
    folder = project_dir(project["id"]) / "input"
    return [str(p) for p in sorted(folder.iterdir())] if folder.exists() else []


def _docs(project: dict[str, Any]) -> dict[str, str]:
    folder = project_dir(project["id"]) / "docs"
    return {stage: str(folder / f"{base}.md") for stage, base in DOC_FILE.items() if (folder / f"{base}.md").exists()}


def start_stage(project: dict[str, Any], stage: str, comment: str = "") -> dict[str, Any] | None:
    """한 단계 초안을 Claude 에게 맡긴다. 같은 단계를 다시 하면 판(버전)을 올린다."""
    if stage not in LABEL or stage == "code":
        raise ValueError(stage)
    prev = project.get("stages", {}).get(stage) or {}
    version = int(prev.get("version") or 0) + 1
    source = {"dev_id": project["id"], "name": project["name"], "stage": stage, "label": LABEL[stage], "version": version,
              "repo": project.get("repo", ""), "project_key": project.get("project_key", ""), "start": project.get("start", ""),
              "meeting_time": project.get("meeting_time", "14:00"), "inputs": _inputs(project), "docs": _docs(project),
              "req_version": project.get("req_version", 1), "epic_key": project.get("epic_key", ""), "comment": comment,
              "jira": project.get("jira", [])[:80], "changes": project.get("changes", [])[-5:]}
    item = _sib("prep_work").create(f"dev_{stage}", f"{project['id']}:{stage}:v{version}", f"{project['name']} {LABEL[stage]}" + (f" ({version}판)" if version > 1 else ""),
                                    source, due=project.get("start", ""), repo=project.get("repo", ""), project=project.get("repo_name", ""))
    if item:
        project.setdefault("stages", {})[stage] = {"prep_id": item["id"], "status": "preparing", "version": version, "at": _now()}
        if stage != "change":
            project["stage"] = stage
        save(project)
    return item


RESTARTABLE = ("req", "plan", "design", "manual", "slides")


def restart_stage(pid: str, stage: str, comment: str = "", via: str = "hub") -> dict[str, Any]:
    """산출물 한 단계를 다시 만들게 맡긴다(PC·폰 공통). 이미 준비 중이면 아무것도 안 한다."""
    project = load(pid)
    if not project:
        raise KeyError(pid)
    if stage not in RESTARTABLE:
        raise ValueError("다시 만들 수 있는 단계가 아닙니다")
    current = (project.get("stages") or {}).get(stage) or {}
    pending = _sib("prep_work").get(current.get("prep_id", "")) if current.get("prep_id") else None
    if pending and pending.get("status") in ("preparing", "review"):
        return {"ok": False, "prep_id": pending["id"], "error": "이미 준비 중이거나 승인 대기입니다. 승인 대기에서 '다시 준비'를 쓰세요", "via": via}
    item = start_stage(project, stage, comment=str(comment or "")[:300])
    return {"ok": bool(item), "prep_id": item["id"] if item else "", "error": "" if item else "이미 준비 중입니다", "via": via}


def request_change(pid: str, text: str, via: str = "hub") -> dict[str, Any]:
    project = load(pid)
    if not project:
        raise KeyError(pid)
    text = str(text or "").strip()
    if len(text) < 4:
        raise ValueError("바뀐 요구사항을 적어 주세요")
    n = len(project.get("changes") or []) + 1
    (project_dir(pid) / "input" / f"변경요청_{n:02d}.md").write_text(f"# 요구사항 변경 요청 {n}\n\n{text}\n", encoding="utf-8")
    project.setdefault("changes", []).append({"n": n, "text": text[:2000], "status": "preparing", "at": _now(), "via": via})
    save(project)
    item = start_stage(project, "change", comment=f"변경 요청 {n}: {text[:300]}")
    return {"ok": True, "project": load(pid), "prep_id": item["id"] if item else ""}


# --- 승인 처리 (prep_work.decide 에서 부른다) ----------------------------------------

def _source(item: dict[str, Any]) -> dict[str, Any]:
    try:
        return json.loads((_sib("prep_work").item_dir(item) / "source.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def plan_preview(item: dict[str, Any]) -> dict[str, Any]:
    """계획서 승인 화면에 보여 줄 'Jira 에 만들 것·잡을 회의'."""
    folder = _sib("prep_work").item_dir(item)
    plan = _read_json(folder / "plan.json") or {}
    meetings = _read_json(folder / "meetings.json") or []
    tasks = plan.get("tasks") or []
    project = load(str((_source(item) or {}).get("dev_id") or "")) or {}
    return {"epic": next(iter((plan.get("epics") or {}).values()), ""), "epic_key": project.get("epic_key", ""), "tasks": [{"summary": t.get("summary"), "start": t.get("start"), "end": t.get("end"),
            "subtasks": len(t.get("subtasks") or []), "code": bool(t.get("code")), "done": bool(t.get("done")),
            "subs": [{"summary": s.get("summary"), "start": s.get("start"), "end": s.get("end"), "done": bool(s.get("done"))}
                     for s in (t.get("subtasks") or []) if isinstance(s, dict)][:30]} for t in tasks][:60],
            "subtask_count": sum(len(t.get("subtasks") or []) for t in tasks),
            "meetings": [m for m in meetings if isinstance(m, dict)][:12]}


def register_plan(item: dict[str, Any], provider: Any) -> dict[str, Any]:
    """계획서 최종 승인 = Jira 등록 확인. 에픽 → 작업·부작업 → 회의 예약."""
    src = _source(item)
    project = load(src.get("dev_id", ""))
    if not project:
        return {"ok": False, "error": "개발 정보를 찾지 못했습니다"}
    if provider is None:
        return {"ok": False, "error": "Jira 연결이 없습니다. PC 의 킴스 허브가 켜져 있을 때 승인해 주세요"}
    folder = _sib("prep_work").item_dir(item)
    raw = _read_json(folder / "plan.json")
    if not isinstance(raw, dict) or not raw.get("tasks"):
        return {"ok": False, "error": "plan.json 에 작업이 없습니다. 다시 준비하세요"}
    from workflow.jira_plan_register import PlanRunStore, register_plan as jira_register, validate_plan

    epic_name = next(iter((raw.get("epics") or {}).values()), "") or f"{project['name']} 개발"
    epic_key = project.get("epic_key", "")
    tasks = raw.get("tasks") or []
    if not epic_key:
        starts = sorted(t.get("start") for t in tasks if t.get("start"))
        ends = sorted(t.get("end") for t in tasks if t.get("end"))
        epic_key = provider.create_issue("epic", epic_name, f"킴스 허브 새 개발 '{project['name']}' 큰틀", starts[0] if starts else "",
                                         ends[-1] if ends else "", "", project_key=project["project_key"], report_required=project.get("report_required", "yes")) or ""
        if not epic_key:
            return {"ok": False, "error": f"큰틀(에픽)을 만들지 못했습니다: {getattr(provider, 'last_error', '')}"[:200]}
        project["epic_key"] = epic_key
        save(project)
    for t in tasks:
        t["epic"] = epic_key
    plan, errors = validate_plan({"epics": {epic_key: epic_name}, "tasks": tasks})
    if errors:
        return {"ok": False, "error": "계획 형식 오류: " + "; ".join(errors[:3])}
    created = jira_register(plan, provider, project["project_key"], store=PlanRunStore(REPO_ROOT / "reports" / "jira_plan_runs"))
    failed = [c for c in created if not c.get("key")]
    # 계획서에 이미 끝났다고 적은 작업·부작업("done": true)은 등록하면서 바로 완료로 바꾼다 (2026-12-17 EOL 컨셉 협의).
    done_names = {t.get("summary") for t in tasks if t.get("done")} | {
        s.get("summary") for t in tasks for s in (t.get("subtasks") or []) if isinstance(s, dict) and s.get("done")}
    closed = 0
    for c in sorted(created, key=lambda c: c.get("kind") != "부작업"):  # 부작업을 먼저 닫아야 작업이 닫힌다
        if c.get("key") and c.get("summary") in done_names and not c.get("reused"):
            closed += bool(provider.complete_issue(c["key"], "계획 등록 때 이미 끝난 일 (프로그램 계획서에 완료로 표시)"))
    code_flags = {t.get("summary"): bool(t.get("code")) for t in tasks}
    project["jira"] = [{"key": c["key"], "summary": c["summary"], "kind": c.get("kind", ""), "start": c.get("start", ""), "end": c.get("end", ""),
                        "code": code_flags.get(c["summary"], False) if c.get("kind") == "작업" else False} for c in created if c.get("key")]
    meetings = reserve_meetings(project, _read_json(folder / "meetings.json") or [])
    project["meetings"] = meetings
    save(project)
    note = f"Jira 큰틀 {epic_key}, 작업·부작업 {len(project['jira'])}건 등록" + (f", 완료 처리 {closed}건" if closed else "") + (f", 실패 {len(failed)}건" if failed else "") + f", 회의 {sum(1 for m in meetings if m.get('ok'))}건 예약"
    return {"ok": True, "note": note, "epic": epic_key, "failed": len(failed)}


def reserve_meetings(project: dict[str, Any], meetings: list[Any]) -> list[dict[str, Any]]:
    out = []
    chat = _sib("hub_chat")
    for m in meetings[:12]:
        if not isinstance(m, dict):
            continue
        day, title = str(m.get("date") or ""), str(m.get("title") or "").strip()[:40]
        when = str(m.get("time") or project.get("meeting_time") or "14:00")
        minutes = int(m.get("minutes") or 60)
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) or not title or day < date.today().isoformat():
            out.append({**m, "ok": False, "error": "날짜·제목이 없거나 지난 날짜"})
            continue
        text = f"회의: {int(day[5:7])}/{int(day[8:10])} {when} {project['name'][:20]} {title} ({minutes}분)"
        res = chat.visit_api("add", text=text)
        item = res.get("item") or {}
        out.append({"date": day, "time": when, "title": title, "minutes": minutes, "ok": bool(res.get("ok")), "code": item.get("code", ""),
                    "error": "" if res.get("ok") else str(res.get("error") or "")[:120]})
    return out


def _render(project: dict[str, Any], stage: str, md_path: Path) -> list[str]:
    doc_html = _sib("doc_html")
    folder = project_dir(project["id"]) / "docs"
    folder.mkdir(parents=True, exist_ok=True)
    base = DOC_FILE[stage]
    text = md_path.read_text(encoding="utf-8", errors="replace")
    version = (project.get("stages", {}).get(stage) or {}).get("version", 1)
    if (folder / f"{base}.md").exists():
        hist = folder / "history"
        hist.mkdir(exist_ok=True)
        shutil.copy2(folder / f"{base}.md", hist / f"{base}_v{max(1, version - 1)}_{datetime.now():%Y%m%d%H%M}.md")
    (folder / f"{base}.md").write_text(text, encoding="utf-8")
    images = md_path.parent / "images"
    if images.is_dir() and images.resolve() != (folder / "images").resolve():
        shutil.copytree(images, folder / "images", dirs_exist_ok=True)
    title = f"{project['name']} {LABEL[stage]}"
    meta = f"{version}판 · {date.today().isoformat()} · 요구사항 {project.get('req_version', 1)}판 기준"
    out = [str(folder / f"{base}.md")]
    if stage == "slides":
        (folder / f"{base}.html").write_text(doc_html.render_slides(title, text, folder), encoding="utf-8")
        (folder / f"{base}.json").write_text(json.dumps(doc_html.slides_outline(text), ensure_ascii=False, indent=1), encoding="utf-8")
        out += [str(folder / f"{base}.html"), str(folder / f"{base}.json")]
    else:
        (folder / f"{base}.html").write_text(doc_html.render_doc(title, text, meta, folder), encoding="utf-8")
        out.append(str(folder / f"{base}.html"))
    for path in out:
        if path.endswith((".md", ".html")):
            try:
                _sib("doc_registry").register(Path(path), by="claude", title=f"{title}{' (HTML)' if path.endswith('.html') else ''}", kind="dev", note="개발 산출물 승인")
            except Exception:
                pass
    return out


def _stage_md(item: dict[str, Any], stage: str) -> Path | None:
    folder = _sib("prep_work").item_dir(item)
    want = folder / f"{DOC_FILE.get(stage, '')}.md"
    if want.exists():
        return want
    mds = [p for p in folder.glob("*.md") if p.name != "변경영향분석.md"]
    return mds[0] if mds else None


def on_approved(item: dict[str, Any]) -> str:
    """준비함에서 최종 완료 승인된 뒤: 문서를 산출물로 옮기고 다음 단계를 맡긴다."""
    src = _source(item)
    project = load(src.get("dev_id", ""))
    if not project:
        return ""
    kind = item["kind"]
    if kind == "code":
        rec = next((c for c in project.get("code_items") or [] if c.get("prep_id") == item["id"]), None)
        if rec:
            rec.update(status="approved", branch=item.get("branch", ""))
        save(project)
        return _maybe_after_code(project)
    stage = kind.removeprefix("dev_")
    project.setdefault("stages", {}).setdefault(stage, {}).update(status="approved", approved_at=_now())
    if stage == "change":
        return _apply_change(project, item)
    md = _stage_md(item, stage)
    if md:
        _render(project, stage, md)
    save(project)
    nxt = NEXT.get(stage, "")
    if nxt == "code":
        return start_code(project)
    if nxt:
        start_stage(load(project["id"]) or project, nxt)
        return f"다음 단계: {LABEL[nxt]}"
    project = load(project["id"]) or project
    project["stage"] = "done"
    save(project)
    return "모든 산출물 완료"


def on_dismissed(item: dict[str, Any]) -> None:
    src = _source(item)
    project = load(src.get("dev_id", ""))
    if not project:
        return
    if item["kind"] == "code":
        rec = next((c for c in project.get("code_items") or [] if c.get("prep_id") == item["id"]), None)
        if rec:
            rec["status"] = "dismissed"
        save(project)
        _maybe_after_code(project)
        return
    stage = item["kind"].removeprefix("dev_")
    project.setdefault("stages", {}).setdefault(stage, {}).update(status="dismissed")
    save(project)


def start_code(project: dict[str, Any], keys: list[str] | None = None, comment: str = "") -> str:
    """계획서에서 code 로 표시한 작업마다 코드 변경안을 맡긴다 (저장소가 없으면 건너뛰고 매뉴얼로)."""
    tasks = [j for j in project.get("jira") or [] if j.get("code") and (keys is None or j["key"] in keys)]
    if not project.get("repo") or not tasks:
        if keys is None:
            start_stage(project, "manual")
            return "코드 작업 없음 → 다음 단계: 사용자 매뉴얼"
        return ""
    docs = _docs(project)
    made = 0
    for j in tasks:
        n = sum(1 for c in project.get("code_items") or [] if c.get("key") == j["key"]) + 1
        source = {"dev_id": project["id"], "key": j["key"], "summary": j["summary"], "start": j.get("start", ""), "end": j.get("end", ""),
                  "repo": project["repo"], "project": project.get("repo_name", ""), "docs": docs, "inputs": _inputs(project), "comment": comment}
        item = _sib("prep_work").create("code", f"{j['key']}" + (f":r{n}" if n > 1 else ""), f"{j['key']} {j['summary']}", source,
                                        due=j.get("end", ""), repo=project["repo"], project=project.get("repo_name", ""))
        if item:
            project.setdefault("code_items", []).append({"key": j["key"], "prep_id": item["id"], "status": "preparing", "at": _now()})
            made += 1
    project["stage"] = "code"
    save(project)
    return f"코드 변경안 {made}건 맡김"


def _maybe_after_code(project: dict[str, Any]) -> str:
    items = project.get("code_items") or []
    if items and all(c.get("status") in ("approved", "dismissed") for c in items) and not (project.get("stages", {}).get("manual") or {}).get("prep_id"):
        start_stage(project, "manual")
        return "코드 끝 → 다음 단계: 사용자 매뉴얼"
    return ""


def _apply_change(project: dict[str, Any], item: dict[str, Any]) -> str:
    folder = _sib("prep_work").item_dir(item)
    notes = []
    req = folder / f"{DOC_FILE['req']}.md"
    if req.exists():
        project["req_version"] = int(project.get("req_version") or 1) + 1
        project.setdefault("stages", {}).setdefault("req", {})["version"] = project["req_version"]
        _render(project, "req", req)
        notes.append(f"요구사항 {project['req_version']}판")
    impact = folder / "변경영향분석.md"
    if impact.exists():
        dest = project_dir(project["id"]) / "docs" / f"변경영향분석_{len(project.get('changes') or [])}.md"
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(impact, dest)
        _sib("doc_registry").register(dest, by="claude", title=f"{project['name']} 변경 영향 분석", kind="dev", note="요구사항 변경 승인")
    delta = _read_json(folder / "plan_delta.json") or {}
    if project.get("changes"):
        project["changes"][-1]["status"] = "approved"
    save(project)
    for dc in (delta.get("date_changes") or [])[:20]:
        try:
            _sib("hub_routes").create_change({"key": dc.get("key"), "type": "dates", "start": dc.get("start", ""), "end": dc.get("end", ""),
                                              "summary": f"요구사항 변경 {len(project.get('changes') or [])}: {dc.get('reason', '')}"[:200]})
            notes.append(f"날짜 변경 {dc.get('key')} 승인 대기")
        except Exception:
            pass
    if delta.get("tasks"):
        (project_dir(project["id"]) / "input" / f"plan_delta_{len(project.get('changes') or [])}.json").write_text(
            json.dumps({"tasks": delta["tasks"]}, ensure_ascii=False, indent=1), encoding="utf-8")
        start_stage(project, "plan", comment="요구사항 변경으로 새로 생긴 작업만 계획에 더한다 (input/plan_delta_*.json). 이미 등록된 작업은 그대로 둔다.")
        notes.append("새 작업 → 계획서 개정판 준비")
    keys = [k for k in delta.get("code") or [] if isinstance(k, str)]
    if keys:
        notes.append(start_code(load(project["id"]) or project, keys, comment=f"요구사항 변경 {len(project.get('changes') or [])} 반영"))
    for stage in [s for s in delta.get("docs") or [] if s in ("design", "manual", "slides")]:
        start_stage(load(project["id"]) or project, stage, comment=f"요구사항 변경 {len(project.get('changes') or [])} 반영 (변경영향분석 참고)")
        notes.append(f"{LABEL[stage]} 개정판 준비")
    return ", ".join(n for n in notes if n)


def view(project: dict[str, Any]) -> dict[str, Any]:
    stages = project.get("stages") or {}
    code = project.get("code_items") or []
    steps = []
    for s in STAGES:
        if s == "code":
            done = sum(1 for c in code if c.get("status") in ("approved", "dismissed"))
            steps.append({"stage": s, "label": LABEL[s], "status": "approved" if code and done == len(code) else "preparing" if code else "",
                          "detail": f"{done}/{len(code)}" if code else ""})
            continue
        st = stages.get(s) or {}
        steps.append({"stage": s, "label": LABEL[s], "status": st.get("status", ""), "version": st.get("version", 0), "prep_id": st.get("prep_id", "")})
    docs = project_dir(project["id"]) / "docs"
    files = [{"stage": s, "label": LABEL[s], "html": f"{DOC_FILE[s]}.html"} for s in DOC_FILE if (docs / f"{DOC_FILE[s]}.html").exists()]
    return {k: project.get(k) for k in ("id", "name", "repo_name", "repo_new", "project_key", "start", "stage", "req_version", "epic_key", "created_at", "updated_at")} | {
        "steps": steps, "files": files, "jira_count": len(project.get("jira") or []), "jira": (project.get("jira") or [])[:30],
        "meetings": project.get("meetings") or [], "changes": [{k: c.get(k) for k in ("n", "status", "at")} | {"text": str(c.get("text", ""))[:200]} for c in project.get("changes") or []],
        "code": [{k: c.get(k) for k in ("key", "status", "branch")} for c in code]}


def listing() -> list[dict[str, Any]]:
    return [view(p) for p in projects()[:20]]
