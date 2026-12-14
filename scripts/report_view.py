"""킴스 허브의 리포트 화면 데이터 (LLM 없이, 열 때마다 git 에서 읽는다).

프로젝트마다 기간(오늘·이번 주·이번 달) 커밋 수, 바뀐 파일과 줄 수, 많이 바뀐 폴더, 최근 커밋,
커밋에 나온 Jira 키, 30일 활동, 커밋 안 한 변경 수를 모은다. 결과는 기간별로 5분 캐시.
startup_projects.json 의 "report": false 인 프로젝트는 건너뛴다 (자동 커밋 등 다른 기능은 "enabled" 를 따른다).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent
PROJECTS_JSON = SCRIPTS_DIR / "startup_projects.json"
TASKS_JSON = REPO_ROOT / "reports" / "schedule" / "tasks.json"
PROGRESS_JSON = REPO_ROOT / "reports" / "schedule" / "progress.json"
KEY_RE = re.compile(r"\b([A-Z][A-Z0-9]+-\d+)\b")
PERIODS = ("day", "week", "month")
PERIOD_LABELS = {"day": "오늘", "week": "이번 주", "month": "이번 달"}
HISTORY_DAYS = 30
CACHE_SECONDS = 300
_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_lock = threading.Lock()


def load_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def load_projects(path: Path | None = None) -> list[dict[str, Any]]:
    data = load_json(path or PROJECTS_JSON, {})
    return [p for p in data.get("projects") or [] if isinstance(p, dict) and p.get("name")]


def in_report(project: dict[str, Any]) -> bool:
    return bool(project.get("enabled", True)) and project.get("report", True) is not False


def set_report(name: str, include: bool, path: Path | None = None) -> dict[str, Any]:
    path = path or PROJECTS_JSON
    with _lock:
        raw = path.read_bytes() if path.exists() else b""
        newline = "\r\n" if b"\r\n" in raw else "\n"
        data = load_json(path, {})
        for project in data.get("projects") or []:
            if isinstance(project, dict) and project.get("name") == name:
                if include:
                    project.pop("report", None)
                else:
                    project["report"] = False
                tmp = path.with_suffix(".tmp")
                text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
                tmp.write_bytes(text.replace("\n", newline).encode("utf-8"))
                os.replace(tmp, path)
                _cache.clear()
                return {"name": name, "report": include}
    raise KeyError("프로젝트를 찾을 수 없습니다")


def period_range(period: str, today: date) -> tuple[date, date, date, date]:
    """(시작, 끝, 앞 기간 시작, 앞 기간 끝). 앞 기간은 같은 길이만큼 바로 앞."""
    if period == "day":
        start = today
    elif period == "week":
        start = today - timedelta(days=today.weekday())
    else:
        start = today.replace(day=1)
    span = (today - start).days + 1
    if period == "month":
        prev_end = start - timedelta(days=1)
        prev_start = prev_end.replace(day=1)
        prev_end = min(prev_end, prev_start + timedelta(days=span - 1))
    else:
        prev_start = start - timedelta(days=7 if period == "week" else 1)
        prev_end = prev_start + timedelta(days=span - 1)
    return start, today, prev_start, prev_end


def _git(path: Path, args: list[str], timeout: int = 40) -> str:
    try:
        return subprocess.run(["git", "--no-optional-locks", "-C", str(path), *args], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def read_log(path: Path, since: date) -> list[dict[str, Any]]:
    """since 이후 커밋 (merge 제외), 파일별 추가·삭제 줄 포함."""
    out = _git(path, ["log", f"--since={since.isoformat()} 00:00", "--no-merges", "--date=short",
                      "--pretty=format:\x1e%h\t%ad\t%s", "--numstat"])
    commits = []
    for block in out.split("\x1e"):
        lines = [ln for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue
        head = lines[0].split("\t", 2)
        if len(head) < 3:
            continue
        files = []
        for ln in lines[1:]:
            parts = ln.split("\t")
            if len(parts) != 3:
                continue
            add = int(parts[0]) if parts[0].isdigit() else 0
            rem = int(parts[1]) if parts[1].isdigit() else 0
            files.append((parts[2], add, rem))
        commits.append({"hash": head[0], "date": head[1], "subject": head[2], "files": files})
    return commits


def area_of(file_path: str) -> str:
    name = file_path.split(" => ")[-1].strip("{}")
    parts = [p for p in name.replace("\\", "/").split("/") if p]
    if len(parts) <= 1:
        return "(최상위)"
    return "/".join(parts[:2]) if len(parts) > 2 else parts[0]


def summarize(commits: list[dict[str, Any]], start: date, end: date) -> dict[str, Any]:
    picked = [c for c in commits if start.isoformat() <= c["date"] <= end.isoformat()]
    files: set[str] = set()
    areas: Counter[str] = Counter()
    keys: Counter[str] = Counter()
    added = removed = 0
    for c in picked:
        for path, add, rem in c["files"]:
            files.add(path)
            areas[area_of(path)] += 1
            added += add
            removed += rem
        keys.update(set(KEY_RE.findall(c["subject"])))
    return {
        "commits": len(picked), "files": len(files), "added": added, "removed": removed,
        "active_days": len({c["date"] for c in picked}),
        "areas": [{"name": n, "count": k} for n, k in areas.most_common(6)],
        "keys": [k for k, _ in keys.most_common(8)],
        "recent": [{"hash": c["hash"], "date": c["date"], "subject": c["subject"][:140],
                    "keys": sorted(set(KEY_RE.findall(c["subject"])))} for c in picked[:8]],
    }


def project_report(project: dict[str, Any], period: str, today: date,
                   commits: list[dict[str, Any]] | None = None, dirty: int | None = None) -> dict[str, Any]:
    path = Path(str(project.get("path") or ""))
    start, end, prev_start, prev_end = period_range(period, today)
    history_start = today - timedelta(days=HISTORY_DAYS - 1)
    exists = (path / ".git").exists()
    if commits is None:
        commits = read_log(path, min(history_start, prev_start)) if exists else []
    if dirty is None:
        dirty = sum(1 for ln in _git(path, ["status", "--porcelain"], 20).splitlines() if ln.strip()) if exists else 0
    last = commits[0]["date"] if commits else (_git(path, ["log", "-1", "--date=short", "--format=%ad"], 20).strip() if exists else "")
    per_day = Counter(c["date"] for c in commits)
    current = summarize(commits, start, end)
    previous = summarize(commits, prev_start, prev_end)
    return {
        "name": str(project.get("name")), "profile": str(project.get("profile") or ""),
        "found": exists or commits != [], "dirty": dirty,
        "last_commit": last,
        "history": [{"date": (history_start + timedelta(days=i)).isoformat(),
                     "count": per_day.get((history_start + timedelta(days=i)).isoformat(), 0)} for i in range(HISTORY_DAYS)],
        "current": current, "previous_commits": previous["commits"],
    }


def jira_by_project(today: date) -> dict[str, list[dict[str, Any]]]:
    snapshot = load_json(TASKS_JSON, {})
    progress = (load_json(PROGRESS_JSON, {}) or {}).get("tasks") or {}
    grouped: dict[str, list[dict[str, Any]]] = {}
    for item in snapshot.get("items") or []:
        if item.get("type") != "task" or item.get("status") == "done" or not item.get("project"):
            continue
        p = progress.get(item.get("key")) or {}
        late = bool(item.get("end") and item["end"] < today.isoformat())
        grouped.setdefault(str(item["project"]).lower(), []).append({
            "key": item.get("key"), "summary": str(item.get("summary") or "")[:80], "end": item.get("end") or "",
            "url": item.get("url") or "", "late": late, "state": p.get("state", ""),
        })
    for items in grouped.values():
        items.sort(key=lambda x: (not x["late"], x["end"] or "9999"))
    return grouped


def build(period: str = "week", today: date | None = None, projects: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    period = period if period in PERIODS else "week"
    today = today or date.today()
    projects = projects if projects is not None else load_projects()
    start, end, prev_start, prev_end = period_range(period, today)
    jira = jira_by_project(today)
    included, skipped = [], []
    for project in projects:
        if not project.get("enabled", True):
            continue
        if not in_report(project):
            skipped.append({"name": str(project["name"]), "profile": str(project.get("profile") or "")})
            continue
        row = project_report(project, period, today)
        row["jira"] = jira.get(row["name"].lower(), [])[:6]
        row["jira_open"] = len(jira.get(row["name"].lower(), []))
        row["jira_late"] = sum(1 for j in jira.get(row["name"].lower(), []) if j["late"])
        included.append(row)
    included.sort(key=lambda r: (-r["current"]["commits"], r["name"]))
    total = {k: sum(r["current"][k] for r in included) for k in ("commits", "files", "added", "removed")}
    return {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "today": today.isoformat(),
        "period": period, "label": PERIOD_LABELS[period], "start": start.isoformat(), "end": end.isoformat(),
        "prev_start": prev_start.isoformat(), "prev_end": prev_end.isoformat(),
        "total": total, "previous_commits": sum(r["previous_commits"] for r in included),
        "active_projects": sum(1 for r in included if r["current"]["commits"]),
        "dirty_projects": sum(1 for r in included if r["dirty"]),
        "projects": included, "skipped": skipped,
    }


def cached(period: str = "week", force: bool = False) -> dict[str, Any]:
    period = period if period in PERIODS else "week"
    now = time.time()
    hit = _cache.get(period)
    if hit and not force and now - hit[0] < CACHE_SECONDS and hit[1].get("today") == date.today().isoformat():
        return hit[1]
    data = build(period)
    _cache[period] = (now, data)
    return data



def render_report_html() -> str:
    try:
        from scripts.design_system import THEME_BUTTON, hub_head
    except ImportError:
        from design_system import THEME_BUTTON, hub_head
    return hub_head("리포트") + REPORT_BODY.replace("<!--THEME_BUTTON-->", THEME_BUTTON, 1)


REPORT_BODY = r"""
<body class="hub-body rep-page">
<header class="hub-top">
  <div class="hub-brand">
    <svg class="hub-logo" viewBox="0 0 512 512" aria-hidden="true"><rect class="hub-logo-bg" width="512" height="512" rx="116"/><rect class="hub-logo-card" x="128" y="150" width="256" height="240" rx="44"/><path class="hub-logo-check" d="M184 276 L236 326 L334 216"/><circle class="hub-logo-dot" cx="372" cy="150" r="42"/></svg>
    <div>
      <h1 class="hub-title">리포트</h1>
      <p class="hub-sub" id="repSub">git 기록을 읽는 중</p>
    </div>
  </div>
  <div class="hub-seg" role="group" aria-label="기간">
    <button class="hub-chip-btn" type="button" data-period="day" aria-pressed="false">오늘</button>
    <button class="hub-chip-btn" type="button" data-period="week" aria-pressed="true">이번 주</button>
    <button class="hub-chip-btn" type="button" data-period="month" aria-pressed="false">이번 달</button>
  </div>
  <span class="hub-spacer"></span>
  <nav class="hub-actions" aria-label="동작">
    <button class="hub-btn" id="btnRecalc" type="button" title="git 기록을 지금 다시 읽습니다">
      <svg class="hub-btn-icon" viewBox="0 0 16 16" aria-hidden="true"><path d="M13.5 8a5.5 5.5 0 1 1-1.7-4"/><path d="M12.4 1.6v2.8H9.6"/></svg>다시 계산</button>
    <a class="hub-btn hub-btn--quiet" href="/hub">
      <svg class="hub-btn-icon" viewBox="0 0 16 16" aria-hidden="true"><rect x="2" y="2.5" width="12" height="11" rx="2"/><path d="M2 6h12M6 6v7.5"/></svg>킴스 허브</a>
    <!--THEME_BUTTON-->
  </nav>
</header>
<main class="rep-main">
  <section class="rep-summary" id="repSummary" aria-label="기간 합계"></section>
  <section class="rep-board" id="repBoard" aria-label="프로젝트별 활동"><p class="rep-loading">git 기록을 읽는 중입니다</p></section>
  <section class="rep-skipped" id="repSkipped" aria-labelledby="skipTitle" hidden></section>
</main>
<div class="hub-toast" id="toast" role="status" aria-live="polite"></div>
<script>
(function () {
  var state = { period: 'week', data: null };
  try { var saved = localStorage.getItem('repPeriod'); if (saved === 'day' || saved === 'week' || saved === 'month') state.period = saved; } catch (e) {}
  var PREV = { day: '어제보다', week: '지난주 같은 기간보다', month: '지난달 같은 기간보다' };
  function $(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function toast(msg) {
    var t = $('toast'); t.textContent = msg; t.classList.add('hub-toast--show');
    clearTimeout(toast._t); toast._t = setTimeout(function () { t.classList.remove('hub-toast--show'); }, 3500);
  }
  function num(n) { return (n || 0).toLocaleString(); }
  function md(s) { return s ? (+s.slice(5, 7)) + '/' + (+s.slice(8, 10)) : ''; }
  function mmdd(s) { return (+s.slice(5, 7)) + '월 ' + (+s.slice(8, 10)) + '일'; }
  function dayDiff(a, b) { return Math.round((new Date(b + 'T00:00:00') - new Date(a + 'T00:00:00')) / 86400000); }
  function lastCommit(day, today) {
    if (!day) return '커밋 기록 없음';
    var n = dayDiff(day, today);
    return n <= 0 ? '오늘 커밋함' : (n === 1 ? '어제 마지막 커밋' : (n > 60 ? md(day).replace('/', '월 ') + '일 마지막 커밋' : n + '일 전 마지막 커밋'));
  }
  function delta(cur, prev) {
    var d = cur - prev;
    if (!cur && !prev) return PREV[state.period].replace('보다', '') + '도 없음';
    if (d === 0) return PREV[state.period].replace('보다', '') + '과 같음';
    return '<span class="' + (d > 0 ? 'rep-up' : 'rep-down') + '">' + PREV[state.period] + ' ' + Math.abs(d) + '건 ' + (d > 0 ? '많음' : '적음') + '</span>';
  }
  function sw(name, on) {
    return '<button class="rep-switch" type="button" role="switch" aria-checked="' + on + '" data-project="' + esc(name) + '" title="' +
      (on ? '끄면 리포트, 주간보고, 브리핑에서 빠집니다' : '켜면 리포트에 다시 넣습니다') + '">리포트에 넣기<span class="rep-switch-track" aria-hidden="true"></span></button>';
  }
  function trace(p, d) {
    var h = p.history || []; if (!h.length) return '';
    var max = Math.max.apply(null, h.map(function (x) { return x.count; }).concat([1]));
    var w = 300 / h.length; var total = 0;
    var rects = h.map(function (x, i) {
      total += x.count;
      var inside = x.date >= d.start && x.date <= d.end;
      var hh = x.count ? Math.max(5, Math.round(x.count * 36 / max)) : 2;
      var cls = !x.count ? 'rep-tick rep-tick--zero' : (inside ? 'rep-tick rep-tick--in' : 'rep-tick');
      return '<rect class="' + cls + '" x="' + (i * w + 1).toFixed(1) + '" y="' + (38 - hh) + '" width="' + (w - 2).toFixed(1) + '" height="' + hh + '"><title>' + esc(md(x.date) + ' 커밋 ' + x.count + '건') + '</title></rect>';
    }).join('');
    rects += '<rect class="rep-tick-today" x="' + ((h.length - 1) * w + 1).toFixed(1) + '" y="41" width="' + (w - 2).toFixed(1) + '" height="3"></rect>';
    return '<div><svg class="rep-trace" viewBox="0 0 300 44" preserveAspectRatio="none" role="img" aria-label="최근 30일 커밋 ' + total + '건">' + rects + '</svg>' +
      '<div class="rep-trace-axis"><span>' + md(h[0].date) + '</span><span>최근 30일 커밋 ' + total + '건, 파란 막대가 이 기간</span><span>오늘</span></div></div>';
  }
  function areas(p) {
    var a = p.current.areas || [];
    if (!a.length) return '<p class="hub-empty">이 기간에 바뀐 파일이 없습니다</p>';
    var max = a[0].count || 1;
    return '<ul class="rep-areas">' + a.map(function (x) {
      return '<li class="rep-area"><span class="rep-area-name" title="' + esc(x.name) + '">' + esc(x.name) + '</span><span class="rep-area-count">' + x.count + '</span>' +
        '<svg class="rep-area-bar" viewBox="0 0 100 4" preserveAspectRatio="none" aria-hidden="true"><rect class="rep-area-track" width="100" height="4" rx="2"></rect>' +
        '<rect class="rep-area-fill" width="' + Math.max(3, Math.round(x.count * 100 / max)) + '" height="4" rx="2"></rect></svg></li>';
    }).join('') + '</ul>';
  }
  function commits(p) {
    var c = p.current.recent || [];
    if (!c.length) return '<p class="hub-empty">이 기간 커밋이 없습니다</p>';
    return '<ul class="rep-commits">' + c.map(function (x) {
      return '<li class="rep-commit"><span class="rep-commit-date">' + md(x.date) + '</span><span class="rep-commit-text" title="' + esc(x.subject) + '">' + esc(x.subject) + '</span></li>';
    }).join('') + '</ul>';
  }
  function jira(p) {
    if (!p.jira_open) return '';
    return '<div><h3 class="rep-sub-title">열린 Jira 작업 ' + p.jira_open + '건' + (p.jira_late ? ', 지연 ' + p.jira_late + '건' : '') + '</h3><ul class="rep-jira">' + p.jira.map(function (j) {
      var key = j.url ? '<a class="rep-key" href="' + esc(j.url) + '" target="_blank" rel="noopener">' + esc(j.key) + '</a>' : '<span class="rep-key">' + esc(j.key) + '</span>';
      return '<li class="rep-jira-item' + (j.late ? ' rep-jira-item--late' : '') + '">' + key + '<span class="rep-jira-text" title="' + esc(j.summary) + '">' + esc(j.summary) + '</span>' +
        '<span class="rep-jira-end">' + (j.end ? md(j.end) + ' 마감' : '마감 없음') + '</span></li>';
    }).join('') + '</ul></div>';
  }
  function card(p, d) {
    var c = p.current;
    var meta = '<span class="hub-chip">' + esc(lastCommit(p.last_commit, d.today)) + '</span>' +
      (p.dirty ? '<span class="hub-chip hub-chip--warn">커밋 안 한 변경 ' + p.dirty + '개</span>' : '') +
      (p.found ? '' : '<span class="hub-chip hub-chip--danger">git 폴더를 찾지 못함</span>');
    return '<article class="rep-proj' + (c.commits ? '' : ' rep-proj--quiet') + '">' +
      '<div class="rep-proj-head"><h2 class="rep-proj-name">' + esc(p.name) + '</h2><span class="hub-spacer"></span>' + sw(p.name, true) + '</div>' +
      '<div class="rep-proj-meta">' + meta + '</div>' +
      '<div class="rep-nums"><span class="rep-big">' + num(c.commits) + '<span class="rep-big-unit">커밋</span></span>' +
      '<span class="rep-num">' + delta(c.commits, p.previous_commits) + '</span>' +
      '<span class="rep-num">파일 <strong>' + num(c.files) + '</strong></span>' +
      '<span class="rep-num">줄 <strong class="rep-add">+' + num(c.added) + '</strong> <strong class="rep-del">−' + num(c.removed) + '</strong></span></div>' +
      trace(p, d) +
      (c.commits ? '<div class="rep-cols"><div><h3 class="rep-sub-title">많이 바뀐 곳</h3>' + areas(p) + '</div><div><h3 class="rep-sub-title">최근 커밋</h3>' + commits(p) + '</div></div>'
        : '<p class="hub-empty">' + esc(state.data && state.data.label || '이 기간') + ' 커밋이 없습니다</p>') +
      jira(p) + '</article>';
  }
  function summary(d) {
    var t = d.total;
    var stats = [
      ['커밋', num(t.commits), delta(t.commits, d.previous_commits)],
      ['바뀐 파일', num(t.files), '프로젝트별로 같은 파일은 한 번만 셉니다'],
      ['바뀐 줄', '<span class="rep-add">+' + num(t.added) + '</span> <span class="rep-del">−' + num(t.removed) + '</span>', '추가한 줄과 지운 줄'],
      ['활동한 프로젝트', d.active_projects + ' / ' + d.projects.length, d.skipped.length ? '건너뛴 ' + d.skipped.length + '개는 빼고 셉니다' : '모든 프로젝트를 넣었습니다'],
      ['커밋 안 한 변경', d.dirty_projects + '개 프로젝트', d.dirty_projects ? '아직 커밋하지 않은 파일이 있습니다' : '모두 커밋했습니다']
    ];
    $('repSummary').innerHTML = stats.map(function (s) {
      return '<div class="rep-stat"><span class="rep-stat-label">' + s[0] + '</span><span class="rep-stat-num">' + s[1] + '</span><span class="rep-stat-sub">' + s[2] + '</span></div>';
    }).join('');
  }
  function skipped(d) {
    var box = $('repSkipped');
    if (!d.skipped.length) { box.hidden = true; box.innerHTML = ''; return; }
    box.hidden = false;
    box.innerHTML = '<div class="hub-card-head"><h2 class="hub-card-title" id="skipTitle">건너뛴 프로젝트</h2><span class="hub-card-meta">' + d.skipped.length + '개</span></div>' +
      d.skipped.map(function (s) { return '<div class="rep-skip-row"><span>' + esc(s.name) + '</span><span class="hub-spacer"></span>' + sw(s.name, false) + '</div>'; }).join('') +
      '<p class="rep-note">건너뛴 프로젝트는 리포트, 주간보고, 아침·저녁 브리핑에서 빠집니다. 저녁 자동 커밋과 Jira 연동은 그대로 합니다.</p>';
  }
  function render(d) {
    state.data = d;
    var range = d.period === 'day' ? mmdd(d.start) : mmdd(d.start) + '부터 ' + mmdd(d.end) + '까지';
    $('repSub').textContent = range + ', ' + d.generated_at.slice(11, 16) + '에 git에서 읽음';
    summary(d);
    $('repBoard').innerHTML = d.projects.length ? d.projects.map(function (p) { return card(p, d); }).join('') : '<p class="rep-loading">리포트에 넣은 프로젝트가 없습니다. 아래 건너뛴 프로젝트에서 켜세요.</p>';
    skipped(d);
  }
  function setPeriod(p) {
    state.period = p;
    document.querySelectorAll('[data-period]').forEach(function (b) { b.setAttribute('aria-pressed', String(b.getAttribute('data-period') === p)); });
    try { localStorage.setItem('repPeriod', p); } catch (e) {}
  }
  function load(force) {
    $('repSub').textContent = 'git 기록을 읽는 중';
    return fetch('/api/report?period=' + state.period + (force ? '&force=1' : ''), { cache: 'no-store' })
      .then(function (r) { return r.json(); }).then(render)
      .catch(function () { $('repSub').textContent = '허브 서버에 연결할 수 없습니다. scripts\\open_hub.cmd 로 다시 켜세요'; });
  }
  document.addEventListener('click', function (ev) {
    var pb = ev.target.closest('[data-period]');
    if (pb) { setPeriod(pb.getAttribute('data-period')); load(false); return; }
    var s = ev.target.closest('[data-project]');
    if (!s) return;
    var include = s.getAttribute('aria-checked') !== 'true';
    var name = s.getAttribute('data-project');
    s.disabled = true;
    fetch('/api/projects/' + encodeURIComponent(name) + '/report', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ include: include }) })
      .then(function (r) { return r.json(); })
      .then(function (res) {
        toast(res.ok ? name + (include ? ' 프로젝트를 리포트에 넣었습니다' : ' 프로젝트를 건너뜁니다') : (res.error || '바꾸지 못했습니다'));
        return load(true);
      })
      .catch(function () { toast('바꾸지 못했습니다'); s.disabled = false; });
  });
  $('btnRecalc').addEventListener('click', function () { var b = this; b.disabled = true; load(true).then(function () { b.disabled = false; }); });
  setPeriod(state.period);
  load(false);
})();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    print(json.dumps(build("week"), ensure_ascii=False)[:3000])
