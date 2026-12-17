"""업무 허브 MCP 도구 구현 (MCP SDK 의존 없음 → 테스트 가능).

모두 허브 프록시(http://localhost:18923)의 공개 API 를 쓴다. Jira 에 직접 쓰는 도구는 없고,
propose_jira_change 는 승인 큐에 요청만 올린다 (허브나 폰에서 사람이 승인해야 반영).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

WORKSPACE_ROOT = Path(__file__).resolve().parents[2]
HUB = os.environ.get("AUTOREPORT_HUB_URL", "http://localhost:18923").rstrip("/")
WEEKLY_DIR = WORKSPACE_ROOT / "reports" / "weekly"

TOOL_SPECS: list[dict[str, Any]] = [
    {"name": "hub_status", "description": "업무 허브 요약: 지연·오늘 마감·진행 중 작업 수, 승인 대기, Jira 갱신/캘린더/폰 포털 상태, LLM 사용량.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "list_approvals", "description": "승인 대기 중인 Jira 변경 요청(마감 변경·완료·댓글)과 커밋 제안 수를 보여준다.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "propose_jira_change",
     "description": "Jira 변경을 승인 큐에 올린다(직접 반영하지 않음). type=dates(end 필수, start 선택), complete, comment(text 필수).",
     "inputSchema": {"type": "object", "properties": {
         "key": {"type": "string", "description": "이슈 키, 예: APPL-123"},
         "type": {"type": "string", "enum": ["dates", "complete", "comment"]},
         "start": {"type": "string", "description": "YYYY-MM-DD"},
         "end": {"type": "string", "description": "YYYY-MM-DD"},
         "text": {"type": "string", "description": "comment 내용"},
         "summary": {"type": "string", "description": "작업 제목(표시용)"}},
         "required": ["key", "type"]}},
    {"name": "get_activity", "description": "메일 확장이 기록한 하루치 활동(메일 요약, 일정 완료, 첨부 요약, Jira 생성 등).",
     "inputSchema": {"type": "object", "properties": {"date": {"type": "string", "description": "YYYY-MM-DD, 기본 오늘"}}}},
    {"name": "get_weekly_digest", "description": "가장 최근 주간보고 초안(Markdown)을 돌려준다.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "generate_weekly_digest", "description": "이번 주 주간보고 초안을 지금 만든다. comments=true 면 작업별 진행 댓글을 승인 큐에 올린다.",
     "inputSchema": {"type": "object", "properties": {"comments": {"type": "boolean"}, "date": {"type": "string"}}}},
    {"name": "refresh_schedule", "description": "Jira 에서 일정을 지금 다시 가져오게 한다(회사망 필요).",
     "inputSchema": {"type": "object", "properties": {}}},
]


def _get(path: str, timeout: int = 10) -> Any:
    with urllib.request.urlopen(HUB + path, timeout=timeout) as response:
        body = response.read().decode("utf-8")
    return json.loads(body) if body.strip().startswith(("{", "[")) else body


def _token() -> str:
    page = _get("/hub")
    match = re.search(r'__PROXY_TOKEN__=("[^"]+")', page if isinstance(page, str) else "")
    if not match:
        raise RuntimeError("허브 토큰을 찾지 못했습니다 (jira_proxy 실행 여부 확인)")
    return json.loads(match.group(1))


def _post(path: str, body: dict[str, Any], timeout: int = 20) -> tuple[int, dict[str, Any]]:
    request = urllib.request.Request(HUB + path, data=json.dumps(body, ensure_ascii=False).encode("utf-8"), method="POST",
                                     headers={"Content-Type": "application/json", "X-Proxy-Token": _token()})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, json.loads(response.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read().decode("utf-8") or "{}")
        except Exception:
            return exc.code, {}


def hub_status(_: dict[str, Any]) -> str:
    d = _get("/api/hub")
    stats = (d.get("schedule") or {}).get("stats") or {}
    refresh = d.get("refresh_status") or {}
    usage = d.get("usage") or {}
    portal = d.get("portal") or {}
    cal = d.get("calendar_status") or {}
    lines = [
        f"지연 {stats.get('overdue', 0)}건, 오늘 마감 {stats.get('due_today', 0)}건, 진행 중 {stats.get('open_tasks', 0)}건",
        f"승인 대기: 변경 {len(d.get('changes_pending') or [])}건, 커밋 제안 {d.get('suggestions_pending', 0)}건",
        "Jira 갱신: " + ("성공 " + str(refresh.get("finished_at", "")) if refresh.get("ok") else "실패 - " + str(refresh.get("error") or "기록 없음")),
        "캘린더: " + (f"{cal.get('calendar_kind', '')} {cal.get('last_sync_at', '')}" if cal.get("ok") else "동기화 기록 없음/실패"),
        "폰 포털: " + ("켜짐" if portal.get("enabled") else "꺼짐") + (f", 마지막 동기화 {portal.get('last_sync_at')}" if portal.get("last_sync_at") else ""),
        f"LLM 오늘 {usage.get('today_tokens', 0):,}/{usage.get('budget', 0):,} 토큰, {usage.get('today_calls', 0)}회",
        f"활동 기록 오늘 {d.get('activity_today', 0)}건",
    ]
    weekly = d.get("weekly") or {}
    if weekly.get("week"):
        lines.append(f"주간보고 {weekly['week']} 초안: 대상 {weekly.get('items', 0)}건")
    return "\n".join(lines)


def list_approvals(_: dict[str, Any]) -> str:
    d = _get("/api/hub")
    rows = []
    for c in d.get("changes_pending") or []:
        what = {"dates": f"마감 {c.get('current_end') or '?'} → {c.get('end')}", "complete": "완료 처리",
                "comment": "댓글: " + str(c.get("text") or "")[:80].replace("\n", " ")}.get(c.get("type"), c.get("type"))
        rows.append(f"- [{c.get('id')}] {c.get('key')} {c.get('summary', '')} | {what} | {c.get('status')}")
    if d.get("suggestions_pending"):
        rows.append(f"- 커밋에서 나온 작업 제안 {d['suggestions_pending']}건 ({d.get('suggestions_date') or '최근'} 리포트) - 리포트 대시보드에서 검토")
    return "\n".join(rows) if rows else "승인 대기 항목이 없습니다."


def propose_jira_change(args: dict[str, Any]) -> str:
    body = {k: args[k] for k in ("key", "type", "start", "end", "text", "summary") if args.get(k)}
    body["source"] = "claude"
    status, res = _post("/api/changes", body)
    if status != 200 or not res.get("ok"):
        return f"요청을 올리지 못했습니다: {res.get('error') or status}"
    change = res.get("change") or {}
    return f"승인 큐에 올렸습니다 [{change.get('id')}] {change.get('key')} ({change.get('type')}). 허브나 폰에서 승인해야 Jira에 반영됩니다."


def get_activity(args: dict[str, Any]) -> str:
    query = f"?date={args['date']}" if args.get("date") else ""
    d = _get("/api/activity" + query)
    events = d.get("events") or []
    if not events:
        return f"{d.get('date')} 활동 기록이 없습니다."
    return "\n".join(f"- {e.get('ts', '')[11:16]} [{e.get('type')}] {e.get('title', '')}" for e in events[-100:])


def get_weekly_digest(_: dict[str, Any]) -> str:
    files = sorted(WEEKLY_DIR.glob("*-W*.md")) if WEEKLY_DIR.exists() else []
    return files[-1].read_text(encoding="utf-8") if files else "아직 만든 주간보고 초안이 없습니다."


def generate_weekly_digest(args: dict[str, Any]) -> str:
    cmd = [sys.executable, str(WORKSPACE_ROOT / "scripts" / "weekly_digest.py")]
    if not args.get("comments"):
        cmd.append("--no-comments")
    if args.get("date"):
        cmd += ["--date", str(args["date"])]
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300, cwd=str(WORKSPACE_ROOT))
    if result.returncode != 0:
        return f"주간보고 생성 실패: {result.stderr[-500:]}"
    return get_weekly_digest({})


def refresh_schedule(_: dict[str, Any]) -> str:
    status, res = _post("/api/schedule/refresh", {})
    return "Jira 일정 갱신을 시작했습니다." if res.get("started") else ("이미 갱신 중입니다." if status == 200 else f"실패: {status}")


HANDLERS = {
    "hub_status": hub_status, "list_approvals": list_approvals, "propose_jira_change": propose_jira_change,
    "get_activity": get_activity, "get_weekly_digest": get_weekly_digest,
    "generate_weekly_digest": generate_weekly_digest, "refresh_schedule": refresh_schedule,
}


# --- Claude 앱에서 우리 시스템을 찾아보고 읽는 도구 (2026-12-14) ---------------------------------------
# 읽기는 허브 공개 API 와 PC 파일로, 쓰기는 허브 확인 카드·승인 큐를 거친다 (Jira·그룹웨어에 직접 쓰지 않음).

REPORTS_DIR = WORKSPACE_ROOT / "reports"
MEETINGS_DIR = REPORTS_DIR / "meetings"
READ_LIMIT = 60000
TEXT_EXT = {".md", ".txt", ".csv", ".json", ".log", ".html", ".htm", ".xml", ".py", ".js", ".ps1", ".cmd", ".yaml", ".yml"}


def _qs(**params: Any) -> str:
    from urllib.parse import urlencode

    pairs = {k: v for k, v in params.items() if v not in (None, "")}
    return ("?" + urlencode(pairs)) if pairs else ""


def _snapshot() -> dict[str, Any]:
    return _get("/api/app/snapshot", timeout=30)


def _scripts_import(name: str):
    scripts = str(WORKSPACE_ROOT / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import importlib

    return importlib.import_module(name)


def search_records(args: dict[str, Any]) -> str:
    query = str(args.get("query") or "").strip()
    if not query:
        return "query 가 필요합니다."
    sources = ",".join(s for s in (args.get("sources") or []) if s)
    d = _get("/api/search" + _qs(q=query, source=sources), timeout=60)
    results = (d.get("results") or [])[: int(args.get("limit") or 20)]
    if not results:
        return f"'{query}' 로 찾은 기록이 없습니다."
    lines = [f"'{query}' 검색 {len(results)}건 (read_document 에 ref 를 주면 문서·회의록 전체를 읽음)"]
    for r in results:
        lines.append(f"- [{r.get('label')}] {r.get('title')} | 날짜 {r.get('date') or '-'} | ref {r.get('source')}:{r.get('ref')}")
        if r.get("snippet"):
            lines.append(f"    {r['snippet']}")
    return "\n".join(lines)


def _allowed_paths() -> dict[str, str]:
    """읽어도 되는 파일: 허브 '파일' 목록(문서 기록부·내 문서 폴더)에 있는 것 + reports 아래."""
    out = {}
    for f in _snapshot().get("files") or []:
        if f.get("path"):
            out[str(f["id"])] = str(f["path"])
            if f.get("doc"):
                out[str(f["doc"])] = str(f["path"])
    return out


def _docx_text(path: Path) -> str:
    import html
    import zipfile

    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8", errors="replace")
    xml = re.sub(r"</w:p>", "\n", xml)
    return html.unescape(re.sub(r"<[^>]+>", "", xml))


def _numbered(names: list[str], pattern: str) -> list[str]:
    hits = [n for n in names if re.fullmatch(pattern, n)]
    return sorted(hits, key=lambda n: int(re.findall(r"(\d+)", n.rsplit("/", 1)[-1])[0]))


def _pptx_text(path: Path) -> str:
    """슬라이드마다 글상자 글자와 발표자 노트."""
    import html
    import zipfile

    def paras(xml: str) -> list[str]:
        out = []
        for p in re.findall(r"<a:p\b[^>]*>(.*?)</a:p>", xml, re.S):
            line = "".join(re.findall(r"<a:t>(.*?)</a:t>", p, re.S)).strip()
            if line:
                out.append(html.unescape(line))
        return out

    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        out = []
        for i, name in enumerate(_numbered(names, r"ppt/slides/slide\d+\.xml"), 1):
            out.append(f"## 슬라이드 {i}")
            out += paras(z.read(name).decode("utf-8", errors="replace"))
            note = name.replace("slides/slide", "notesSlides/notesSlide")
            if note in names:
                lines = [l for l in paras(z.read(note).decode("utf-8", errors="replace")) if not l.isdigit()]
                if lines:
                    out.append("노트: " + " ".join(lines))
        return "\n".join(out)


def _hwpx_text(path: Path) -> str:
    """한글(hwpx) 본문: Contents/section*.xml 의 문단."""
    import html
    import zipfile

    with zipfile.ZipFile(path) as z:
        out = []
        for name in _numbered(z.namelist(), r"Contents/section\d+\.xml"):
            xml = z.read(name).decode("utf-8", errors="replace")
            for p in re.findall(r"<hp:p\b[^>]*>(.*?)</hp:p>", xml, re.S):
                line = "".join(re.findall(r"<hp:t\b[^>]*>(.*?)</hp:t>", p, re.S)).strip()
                if line:
                    out.append(html.unescape(re.sub(r"<[^>]+>", "", line)))
        return "\n".join(out)


def _pdf_text(path: Path, max_pages: int = 300) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise ValueError("pdf 를 읽으려면 pypdf 가 필요합니다 (허브 POST /api/system/mcp_check 가 설치)") from exc
    reader = PdfReader(str(path) if isinstance(path, Path) else path)
    pages = []
    for i, page in enumerate(reader.pages[:max_pages], 1):
        text = (page.extract_text() or "").strip()
        pages.append(f"## {i}쪽\n{text}" if text else f"## {i}쪽\n(글자 없음: 스캔 이미지일 수 있음)")
    return "\n\n".join(pages)


def _xlsx_text(path: Path, max_rows: int = 400) -> str:
    import html
    import zipfile

    with zipfile.ZipFile(path) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            sx = z.read("xl/sharedStrings.xml").decode("utf-8", errors="replace")
            shared = [html.unescape(re.sub(r"<[^>]+>", "", si)) for si in re.findall(r"<si>(.*?)</si>", sx, re.S)]
        out = []
        for name in sorted(n for n in z.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")):
            out.append(f"## {Path(name).stem}")
            sheet = z.read(name).decode("utf-8", errors="replace")
            for row in re.findall(r"<row[^>]*>(.*?)</row>", sheet, re.S)[:max_rows]:
                cells = []
                for attrs, inner in re.findall(r"<c([^>]*)>(.*?)</c>", row, re.S):
                    value = re.search(r"<v>(.*?)</v>", inner, re.S)
                    text = re.search(r"<t[^>]*>(.*?)</t>", inner, re.S)
                    if 't="s"' in attrs and value:
                        idx = int(value.group(1))
                        cells.append(shared[idx] if idx < len(shared) else "")
                    else:
                        cells.append(html.unescape((text or value).group(1)) if (text or value) else "")
                out.append("\t".join(cells))
        return "\n".join(out)


def _read_bytes(path: Path) -> bytes:
    """클라우디움 문서도 읽도록 Release_claude 의 클라우디움 워커를 거친다(scripts/pc_files.py). 워커가 없으면 직접 읽는다."""
    try:
        scripts_dir = str(Path(__file__).resolve().parents[1])
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        import pc_files  # type: ignore

        return pc_files.read_bytes(path)[0]
    except ImportError:
        return path.read_bytes()


def _decode_text(data: bytes) -> str:
    for enc in ("utf-8", "cp949"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def text_from_bytes(name: str, data: bytes) -> str:
    """파일 이름(확장자)과 내용으로 글자를 뽑는다. 폰 보기(portal_files)도 쓴다."""
    import io

    suffix = Path(name).suffix.lower()
    stream = io.BytesIO(data)
    if suffix == ".docx":
        return _docx_text(stream)
    if suffix == ".xlsx":
        return _xlsx_text(stream)
    if suffix == ".pptx":
        return _pptx_text(stream)
    if suffix == ".hwpx":
        return _hwpx_text(stream)
    if suffix == ".pdf":
        return _pdf_text(stream)
    if suffix == ".hwp":
        raise ValueError("예전 한글(.hwp)은 글자를 뽑지 못합니다. 한글에서 hwpx 나 pdf 로 저장하면 읽을 수 있습니다")
    if suffix in TEXT_EXT:
        text = _decode_text(data)
        if suffix in (".html", ".htm"):
            text = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", text, flags=re.S | re.I)
            text = re.sub(r"<[^>]+>", " ", text)
            text = re.sub(r"[ \t]+", " ", text)
        return text
    raise ValueError(f"{suffix} 파일은 글자를 뽑지 못합니다 (md, txt, csv, json, html, docx, xlsx, pptx, hwpx, pdf 만)")


def _read_file(path: Path) -> str:
    return text_from_bytes(path.name, _read_bytes(path))


def read_document(args: dict[str, Any]) -> str:
    ref = str(args.get("ref") or args.get("path") or "").strip()
    if not ref:
        return "ref(검색 결과의 ref, 파일 id, 문서 기록부 id) 또는 path 가 필요합니다."
    if ref.startswith("doc:"):
        ref = ref[4:]
    allowed = _allowed_paths()
    target = allowed.get(ref) or allowed.get("r-" + ref)
    if not target:
        candidate = Path(ref)
        if not candidate.is_absolute():
            candidate = WORKSPACE_ROOT / ref
        resolved = candidate.resolve()
        if str(resolved) in {str(Path(p).resolve()) for p in allowed.values()} or REPORTS_DIR.resolve() in resolved.parents:
            target = str(resolved)
    if not target:
        return "그 파일은 읽을 수 없습니다 (허브 '파일' 목록이나 reports 폴더 안의 것만 읽습니다)."
    path = Path(target)
    if not path.exists():
        return f"파일이 없습니다: {path}"
    try:
        text = _read_file(path)
    except Exception as exc:
        return f"읽지 못했습니다: {exc}"
    start = max(0, int(args.get("offset") or 0))
    chunk = text[start:start + READ_LIMIT]
    more = f"\n\n(… {len(text) - start - len(chunk)}자 더 있음, offset={start + len(chunk)} 로 이어 읽기)" if start + len(chunk) < len(text) else ""
    return f"# {path.name}\n경로: {path}\n\n{chunk}{more}"


def list_meetings(args: dict[str, Any]) -> str:
    notes = (_get("/api/meetings").get("notes") or [])[: int(args.get("limit") or 20)]
    if not notes:
        return "회의록이 없습니다."
    lines = ["회의록 (read_document 에 path 를 주면 전체를 읽음)"]
    for n in notes:
        lines.append(f"- {n['name']} | {'정리됨' if n.get('filled') else 'Claude 정리 전'} | 할 일 {n.get('actions', 0)}개 | path reports/meetings/{n['name']}.md")
    return "\n".join(lines)


def list_mails(args: dict[str, Any]) -> str:
    query = str(args.get("query") or "").strip().lower()
    unread = bool(args.get("unread_only"))
    log = _scripts_import("mail_log")
    mails = sorted(log.load()["mails"].items(), key=lambda kv: kv[1].get("date", ""), reverse=True)
    rows = []
    for key, m in mails:
        text = f"{m.get('subject')} {m.get('from_name')} {m.get('from_email')} {m.get('preview')}".lower()
        if query and query not in text and not (m.get("body") and query in log.body_text(m["body"]).lower()):
            continue
        if unread and m.get("seen"):
            continue
        rows.append((key, m))
    rows = rows[: int(args.get("limit") or 30)]
    if not rows:
        return "조건에 맞는 메일이 없습니다 (메일함 탭이 목록을 불러올 때 기록됩니다)."
    lines = [f"메일 {len(rows)}통 (미리보기 300자, '본문 있음'은 get_mail_body 로 전체를 읽음)"]
    for key, m in rows:
        lines.append(f"- [{key}] {str(m.get('date') or '')[:16]} {m.get('from_name') or m.get('from_email')} | {m.get('subject')}"
                     + (" | 안 읽음" if not m.get("seen") else "") + (" | 첨부" if m.get("attach") else "") + (" | 본문 있음" if m.get("body") else ""))
        if m.get("preview"):
            lines.append(f"    {str(m['preview'])[:300]}")
    return "\n".join(lines)


def get_mail_body(args: dict[str, Any]) -> str:
    """열어 본 메일은 본문(앞 2만 자)이, 답장이 필요한 메일로 잡힌 것은 앞 4000자가 PC 에 있다."""
    subject = str(args.get("subject") or args.get("id") or "").strip()
    if not subject:
        return "subject(메일 제목 일부) 또는 id(list_mails 의 [..])가 필요합니다."
    found = _scripts_import("mail_log").find_body(subject)
    if found:
        first = found[0]
        more = f"\n\n(같은 제목으로 저장된 본문 {len(found) - 1}개 더 있음)" if len(found) > 1 else ""
        return f"[{first['id']}] {first.get('date') or ''}\n{first['text']}{more}"
    requests = _scripts_import("mail_requests")
    items = [r for r in requests.load() if subject in str(r.get("subject") or r.get("summary") or "")]
    for item in items:
        path = requests.body_path(str(item.get("id") or "")) if item.get("id") else None
        if path and Path(path).exists():
            return f"# {item.get('subject') or item.get('summary')}\n보낸 사람: {item.get('sender', '')}\n\n" + Path(path).read_text(encoding="utf-8", errors="replace")
    return "그 메일의 본문은 PC 에 없습니다. 그룹웨어에서 한 번 열면 저장됩니다(지금은 미리보기만: list_mails)."


def get_tasks(args: dict[str, Any]) -> str:
    scope = str(args.get("scope") or "open")
    project = str(args.get("project") or "").lower()
    snap = _snapshot()
    today = str(snap.get("today") or "")
    tasks = [t for t in snap.get("tasks") or [] if not project or project in str(t.get("project") or "").lower()]
    if scope != "all":
        tasks = [t for t in tasks if t.get("status") != "done"]
    if scope == "overdue":
        tasks = [t for t in tasks if t.get("end") and str(t["end"]) < today]
    elif scope == "today":
        tasks = [t for t in tasks if t.get("end") and str(t["end"]) <= today]
    key = str(args.get("key") or "").upper()
    if key:
        tasks = [t for t in snap.get("tasks") or [] if t.get("key") == key]
    if not tasks:
        return "조건에 맞는 Jira 작업이 없습니다."
    lines = [f"Jira 작업 {len(tasks)}건 (오늘 {today})"]
    for t in tasks[:80]:
        lines.append(f"- {t.get('key')} {t.get('summary')} | {t.get('status_name') or t.get('status')} | {t.get('start') or '?'}~{t.get('end') or '?'}"
                     + (f" | 큰틀 {t.get('epic')}" if t.get("epic") else "") + (f" | {t.get('note')}" if t.get("note") else "") + (f" | {t.get('url')}" if t.get("url") else ""))
    return "\n".join(lines)


def get_calendar(args: dict[str, Any]) -> str:
    from datetime import date, timedelta

    snap = _snapshot()
    start = str(args.get("from") or snap.get("today") or date.today().isoformat())
    end = str(args.get("to") or (date.fromisoformat(start[:10]) + timedelta(days=int(args.get("days") or 14))).isoformat())
    rows = [e for e in snap.get("events") or [] if start[:10] <= str(e.get("start") or "")[:10] <= end[:10]]
    due = [t for t in snap.get("tasks") or [] if t.get("status") != "done" and t.get("end") and start[:10] <= str(t["end"]) <= end[:10]]
    lines = [f"{start[:10]} ~ {end[:10]} 일정 {len(rows)}건, Jira 마감 {len(due)}건"]
    for e in sorted(rows, key=lambda x: str(x.get("start"))):
        lines.append(f"- {str(e.get('start'))[:16].replace('T', ' ')} [{e.get('kind')}] {e.get('title')}" + (f" @ {e.get('place')}" if e.get("place") else ""))
    for t in sorted(due, key=lambda x: str(x.get("end"))):
        lines.append(f"- {t.get('end')} [마감] {t.get('key')} {t.get('summary')}")
    return "\n".join(lines)


def get_leave(args: dict[str, Any]) -> str:
    d = _get("/api/app/leave" + _qs(year=args.get("year")))
    lv = d.get("leave") or {}
    if not lv:
        return "근태 기록이 없습니다."
    lines = [f"{lv.get('year')}년 연차: 사용 {lv.get('used')}일, 예정 {lv.get('scheduled')}일, 남음 {lv.get('remaining')}일 / 총 {lv.get('total')}일, 출장 {lv.get('trip_count')}회"]
    for x in (lv.get("items") or [])[:60]:
        lines.append(f"- {x.get('date')}{'~' + x['end'] if x.get('end') and x.get('end') != x.get('date') else ''} {x.get('label')} {x.get('days') or ''}일 {x.get('status')}"
                     + (f" @ {x.get('place')}" if x.get("place") else ""))
    return "\n".join(lines)


def list_files(args: dict[str, Any]) -> str:
    query = str(args.get("query") or "").strip().lower()
    source = str(args.get("source") or "")
    files = [f for f in _snapshot().get("files") or [] if (not source or f.get("source") == source)
             and (not query or query in f"{f.get('title')} {f.get('folder')}".lower())]
    files = files[: int(args.get("limit") or 40)]
    if not files:
        return "조건에 맞는 파일이 없습니다."
    return "\n".join([f"파일 {len(files)}개 (read_document 에 id 를 주면 읽음)"] +
                     [f"- [{f.get('id')}] {f.get('title')} | {f.get('folder')} | {str(f.get('modified') or '')[:16]}" for f in files])


def list_prep(args: dict[str, Any]) -> str:
    items = _get("/api/prep").get("items") or []
    if args.get("status"):
        items = [i for i in items if i.get("status") == args["status"]]
    if not items:
        return "준비함이 비었습니다."
    lines = ["준비함 (최종 승인은 킴스 허브에서 사람이 함)"]
    for i in items[:40]:
        lines.append(f"- [{i.get('id')}] {i.get('label')} {i.get('key') or ''} {i.get('title')} | {i.get('status_label') or i.get('status')}"
                     + (f" | 파일 {', '.join(str(f.get('name') if isinstance(f, dict) else f) for f in i.get('files') or [])}" if i.get("files") else ""))
    return "\n".join(lines)


def list_dev(_: dict[str, Any]) -> str:
    d = _get("/api/dev")
    items = d.get("items") or d.get("projects") or []
    if not items:
        return "진행 중인 새 개발이 없습니다."
    return "\n".join(f"- [{p.get('id')}] {p.get('name')} | 단계 {p.get('stage')} | 저장소 {p.get('repo_name') or '-'} | Jira {p.get('jira_count', 0)}건 | 산출물 {len(p.get('files') or [])}개" for p in items)


def add_schedule(args: dict[str, Any]) -> str:
    kind = str(args.get("kind") or "meeting")
    when = f"{int(args['date'][5:7])}/{int(args['date'][8:10])} {args['time']}"
    title = str(args.get("title") or "").strip()
    minutes = int(args.get("minutes") or 60)
    text = {"meeting": f"회의: {when} {title} ({minutes}분)", "visit": f"일정: {when} {title}" + (f", {args['address']}" if args.get("address") else ""),
            "appt": f"약속: {when} {title}" + (f", {args['address']}" if args.get("address") else "")}.get(kind)
    if not text:
        return "kind 는 meeting, visit, appt 중 하나입니다."
    status, res = _post("/api/chat", {"message": text})
    return str(res.get("text") or res.get("error") or status)


def request_leave_form(args: dict[str, Any]) -> str:
    text = str(args.get("text") or "").strip()
    if not text:
        return "text 가 필요합니다. 예: '1월 5일 연차, 사유 개인 사정, 결재 이류환 이영우'"
    status, res = _post("/api/chat", {"message": text})
    card = res.get("card") or {}
    return (f"킴스 허브에 확인 카드를 올렸습니다: {card.get('title')}. 허브에서 '{card.get('button')}'을 눌러야 신청서가 채워지고, 상신은 직접 합니다."
            if card else str(res.get("text") or res.get("error") or status))


TOOL_SPECS += [
    {"name": "search_records", "description": "킴스 허브 통합 검색: 메일(제목·보낸 사람·미리보기), 회의록·문서 기록부 본문, Jira, 커밋, 활동, PC 내 문서 폴더 파일 이름, 그룹웨어 결재 문서. 걸린 줄과 ref 를 돌려준다.",
     "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}, "sources": {"type": "array", "items": {"type": "string", "enum": ["mail", "doc", "jira", "commit", "activity", "file", "gw"]}},
                                                      "limit": {"type": "integer"}}, "required": ["query"]}},
    {"name": "read_document", "description": "문서·회의록·PC 파일의 글자를 읽는다 (md, txt, csv, json, html, docx, xlsx, pptx 슬라이드·노트, hwpx, pdf). ref 는 search_records/list_files 의 ref·id, 또는 reports 아래 경로. 길면 offset 으로 이어 읽기.",
     "inputSchema": {"type": "object", "properties": {"ref": {"type": "string"}, "path": {"type": "string"}, "offset": {"type": "integer"}}}},
    {"name": "list_meetings", "description": "회의록 목록 (정리 여부, 할 일 수, 경로).", "inputSchema": {"type": "object", "properties": {"limit": {"type": "integer"}}}},
    {"name": "list_mails", "description": "기록된 그룹웨어 메일 (날짜, 보낸 사람, 제목, 미리보기 300자, 본문 저장 여부). query 는 제목·보낸 사람·미리보기·저장된 본문에서 찾는다. unread_only.",
     "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}, "unread_only": {"type": "boolean"}, "limit": {"type": "integer"}}}},
    {"name": "get_mail_body", "description": "메일 본문 읽기: 그룹웨어에서 한 번 연 메일은 본문(앞 2만 자)이 PC 에 저장돼 있다. subject(제목 일부) 또는 id(list_mails 의 [..]).",
     "inputSchema": {"type": "object", "properties": {"subject": {"type": "string"}, "id": {"type": "string"}}}},
    {"name": "get_tasks", "description": "Jira 작업. scope: open(기본), today(오늘까지 마감), overdue(지연), all. key 로 한 건, project 로 거르기.",
     "inputSchema": {"type": "object", "properties": {"scope": {"type": "string", "enum": ["open", "today", "overdue", "all"]}, "key": {"type": "string"}, "project": {"type": "string"}}}},
    {"name": "get_calendar", "description": "일정: 회의·방문·약속·근태와 Jira 마감. from/to(YYYY-MM-DD) 또는 days(기본 14).",
     "inputSchema": {"type": "object", "properties": {"from": {"type": "string"}, "to": {"type": "string"}, "days": {"type": "integer"}}}},
    {"name": "get_leave", "description": "연차·출장 현황과 날짜별 기록.", "inputSchema": {"type": "object", "properties": {"year": {"type": "integer"}}}},
    {"name": "list_files", "description": "킴스 허브 '파일' 목록: source=registry(문서 기록부), folder(PC 내 문서 폴더), groupware(결재 문서). query 로 거르기.",
     "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}, "source": {"type": "string", "enum": ["registry", "folder", "groupware"]}, "limit": {"type": "integer"}}}},
    {"name": "list_prep", "description": "준비함: 미리 만든 회신 초안·문서·코드 변경안·개발 산출물과 상태.", "inputSchema": {"type": "object", "properties": {"status": {"type": "string"}}}},
    {"name": "list_dev", "description": "새 개발 프로젝트와 단계.", "inputSchema": {"type": "object", "properties": {}}},
    {"name": "add_schedule", "description": "회의·방문·약속 일정을 킴스 허브에 넣는다 (카카오톡 캘린더·폰 알림까지). kind: meeting|visit|appt, date YYYY-MM-DD, time HH:MM.",
     "inputSchema": {"type": "object", "properties": {"kind": {"type": "string", "enum": ["meeting", "visit", "appt"]}, "date": {"type": "string"}, "time": {"type": "string"},
                                                      "title": {"type": "string"}, "minutes": {"type": "integer"}, "address": {"type": "string"}}, "required": ["date", "time", "title"]}},
    {"name": "request_leave_form", "description": "근태신청서 채우기 확인 카드를 킴스 허브에 올린다 (사람이 허브에서 눌러야 채움, 상신은 사람이). text 예: '1월 5일 연차, 사유 개인 사정, 결재 이류환 이영우'.",
     "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}},
]
HANDLERS.update({
    "search_records": search_records, "read_document": read_document, "list_meetings": list_meetings, "list_mails": list_mails,
    "get_mail_body": get_mail_body, "get_tasks": get_tasks, "get_calendar": get_calendar, "get_leave": get_leave, "list_files": list_files,
    "list_prep": list_prep, "list_dev": list_dev, "add_schedule": add_schedule, "request_leave_form": request_leave_form,
})
