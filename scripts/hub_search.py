"""통합 검색 (계획서 F2, 2026-12-11 바꿈: sqlite-vec·임베딩 대신 SQLite FTS5 전문 검색).

커밋 메시지, 기록된 메일(제목·보낸 사람·미리보기), Jira 작업, 문서 기록부의 문서 본문(회의록 포함), 활동 기록,
PC 내 문서 폴더의 파일 이름, 그룹웨어 결재 문서 제목을 한 색인에 넣고 찾는다.
API 호출·새 설치 없음. 색인은 reports/search/index.sqlite, 10분이 지나면 찾을 때 다시 만든다.
한국어는 trigram 토크나이저로 부분 일치를 찾고, 두 글자 이하 낱말은 LIKE 로 찾는다.
Gemini 로 넘길 때(for_llm=True)는 메일 미리보기·문서 본문 발췌를 빼고 제목만 보낸다.
"""
from __future__ import annotations

import json
import re
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent
INDEX_DB = REPO_ROOT / "reports" / "search" / "index.sqlite"
PROJECTS_JSON = SCRIPTS_DIR / "startup_projects.json"
TASKS_JSON = REPO_ROOT / "reports" / "schedule" / "tasks.json"
ACTIVITY_DIR = REPO_ROOT / "reports" / "activity"
REBUILD_SECONDS = 600
COMMIT_DAYS = 365
ACTIVITY_DAYS = 180
SOURCE_LABELS = {"commit": "커밋", "mail": "메일", "jira": "Jira", "doc": "문서", "activity": "활동", "file": "파일", "gw": "결재", "attach": "메일 첨부"}
TEXT_SUFFIXES = {".md", ".txt", ".json", ".csv", ".html"}
_lock = threading.Lock()


def _sib(name: str):
    import importlib

    for full in (f"scripts.{name}", name):
        if full in sys.modules:
            return sys.modules[full]
    try:
        return importlib.import_module(f"scripts.{name}")
    except ImportError:
        return importlib.import_module(name)


def _json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def collect_commits(projects: list[dict[str, Any]] | None = None, days: int = COMMIT_DAYS) -> list[tuple]:
    projects = projects if projects is not None else (_json(PROJECTS_JSON, {}).get("projects") or [])
    since = (date.today() - timedelta(days=days)).isoformat()
    rows = []
    for p in projects:
        path = Path(str(p.get("path") or ""))
        if not p.get("enabled", True) or not (path / ".git").exists():
            continue
        try:
            out = subprocess.run(["git", "--no-optional-locks", "-C", str(path), "log", f"--since={since}", "--no-merges",
                                  "--date=short", "--pretty=format:%h\t%ad\t%s"], capture_output=True, text=True,
                                 encoding="utf-8", errors="replace", timeout=60).stdout
        except (OSError, subprocess.SubprocessError):
            continue
        for line in out.splitlines():
            parts = line.split("\t", 2)
            if len(parts) == 3:
                rows.append(("commit", f"{p.get('name')}@{parts[0]}", parts[2], str(p.get("name") or ""), parts[1], ""))
    return rows


def collect_mails() -> list[tuple]:
    log = _sib("mail_log")
    rows = []
    for muid, m in (log.load().get("mails") or {}).items():
        body = log.body_text(m["body"])[:20000] if m.get("body") else ""
        rows.append(("mail", str(muid), str(m.get("subject") or ""), f"{m.get('from_name') or ''} {body or m.get('preview') or ''}".strip(),
                     str(m.get("date") or "")[:10], ""))
    return rows


def collect_jira() -> list[tuple]:
    rows = []
    for it in _json(TASKS_JSON, {}).get("items") or []:
        rows.append(("jira", str(it.get("key") or ""), f"{it.get('key')} {it.get('summary') or ''}",
                     " ".join(str(it.get(k) or "") for k in ("status_name", "project", "epic_summary", "type")),
                     str(it.get("end") or ""), str(it.get("url") or "")))
    return rows


def collect_docs() -> list[tuple]:
    rows = []
    for d in _sib("doc_registry").listing(500):
        path = Path(str(d.get("local_path") or ""))
        text = ""
        if path.suffix.lower() in TEXT_SUFFIXES and path.exists():
            try:
                text = path.read_text(encoding="utf-8", errors="replace")[:20000]
            except OSError:
                text = ""
        rows.append(("doc", str(d.get("id") or ""), str(d.get("title") or path.name), text,
                     str(d.get("updated_at") or "")[:10], f"/hub/doc/{d.get('id')}" if d.get("id") else ""))
    return rows


def collect_files() -> list[tuple]:
    """PC 의 내 문서 폴더 파일(이름·폴더만, 내용은 안 읽음). 폴더 훑기는 app_data 가 캐시해 둔 것을 쓴다."""
    rows = []
    for f in _sib("app_data").folder_files(wait=False) or []:
        rows.append(("file", str(f.get("id") or ""), str(f.get("title") or ""), f"{f.get('folder') or ''} {f.get('path') or ''}".strip(),
                     str(f.get("modified") or "")[:10], ""))
    return rows


def collect_gw() -> list[tuple]:
    """메일 확장이 받아 둔 그룹웨어 결재 문서(제목·상태)."""
    rows = []
    for d in _sib("app_data").groupware_files() or []:
        rows.append(("gw", str(d.get("id") or ""), str(d.get("title") or ""), f"{d.get('folder') or ''} {d.get('status') or ''}".strip(),
                     str(d.get("modified") or "")[:10], ""))
    return rows


def collect_attach() -> list[tuple]:
    """메일 첨부(mail_attach 가 PC 에 저장한 것): 파일 이름·보낸 사람·제목 + 뽑은 글자."""
    return _sib("mail_attach").search_rows()


def collect_activity(days: int = ACTIVITY_DAYS) -> list[tuple]:
    rows = []
    if not ACTIVITY_DIR.exists():
        return rows
    since = (date.today() - timedelta(days=days)).isoformat()
    for path in sorted(ACTIVITY_DIR.glob("*.jsonl")):
        if path.stem < since:
            continue
        for i, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines()):
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            meta = ev.get("metadata") or {}
            body = " ".join(str(meta.get(k) or "") for k in ("jiraKey", "key", "subject", "sender", "filename") if meta.get(k))
            rows.append(("activity", f"{path.stem}#{i}", str(ev.get("title") or ev.get("type") or ""), f"{ev.get('type') or ''} {body}".strip(),
                         path.stem, ""))
    return rows


def _connect() -> sqlite3.Connection:
    INDEX_DB.parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(str(INDEX_DB), timeout=10)


def rebuild(rows: list[tuple] | None = None) -> int:
    if rows is None:
        rows = []
        for fn in (collect_commits, collect_mails, collect_jira, collect_docs, collect_activity, collect_files, collect_gw, collect_attach):
            try:
                rows += fn()
            except Exception:
                continue
    with _lock:
        tmp = INDEX_DB.with_suffix(".tmp")
        tmp.parent.mkdir(parents=True, exist_ok=True)
        if tmp.exists():
            tmp.unlink()
        con = sqlite3.connect(str(tmp))
        try:
            con.execute("CREATE VIRTUAL TABLE docs USING fts5(source UNINDEXED, ref UNINDEXED, title, body, day UNINDEXED, url UNINDEXED, tokenize='trigram')")
        except sqlite3.OperationalError:
            con.execute("CREATE TABLE docs (source, ref, title, body, day, url)")
        con.executemany("INSERT INTO docs VALUES (?, ?, ?, ?, ?, ?)", rows)
        con.execute("CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT)")
        con.execute("INSERT INTO meta VALUES ('built_at', ?)", (str(time.time()),))
        con.commit()
        con.close()
        tmp.replace(INDEX_DB)
    return len(rows)


def ensure(force: bool = False) -> None:
    fresh = INDEX_DB.exists() and time.time() - INDEX_DB.stat().st_mtime < REBUILD_SECONDS
    if force or not fresh:
        rebuild()


def _snippet(text: str, terms: list[str], width: int = 70) -> str:
    low = text.lower()
    pos = min((low.find(t.lower()) for t in terms if low.find(t.lower()) >= 0), default=-1)
    if pos < 0:
        return text[:width].replace("\n", " ")
    start = max(0, pos - width // 3)
    return ("…" if start else "") + text[start:start + width].replace("\n", " ") + ("…" if start + width < len(text) else "")


def search(query: str, limit: int = 20, sources: list[str] | None = None, for_llm: bool = False, build: bool = True) -> dict[str, Any]:
    terms = [t for t in re.split(r"\s+", str(query or "").strip()) if t][:6]
    if not terms:
        return {"query": query, "results": []}
    if build:
        ensure()
    con = _connect()
    try:
        fts = bool(con.execute("SELECT 1 FROM sqlite_master WHERE name='docs' AND sql LIKE '%fts5%'").fetchone())
        where_src = ""
        params: list[Any] = []
        if sources:
            where_src = " AND source IN (%s)" % ",".join("?" * len(sources))
        if fts and all(len(t) >= 3 for t in terms):
            match = " AND ".join('"' + t.replace('"', '""') + '"' for t in terms)
            sql = f"SELECT source, ref, title, body, day, url FROM docs WHERE docs MATCH ?{where_src} ORDER BY bm25(docs, 0, 0, 5.0, 1.0) LIMIT ?"
            params = [match, *(sources or []), limit]
        else:
            like = " AND ".join("(title LIKE ? OR body LIKE ?)" for _ in terms)
            sql = f"SELECT source, ref, title, body, day, url FROM docs WHERE {like}{where_src} ORDER BY day DESC LIMIT ?"
            for t in terms:
                params += [f"%{t}%", f"%{t}%"]
            params += [*(sources or []), limit]
        rows = con.execute(sql, params).fetchall()
    finally:
        con.close()
    results = []
    for source, ref, title, body, day, url in rows:
        item = {"source": source, "label": SOURCE_LABELS.get(source, source), "ref": ref, "title": title[:160], "date": day, "url": url}
        if not for_llm or source in ("commit", "jira", "file", "gw"):
            item["snippet"] = _snippet(body if any(t.lower() in (body or "").lower() for t in terms) else title, terms)
        results.append(item)
    return {"query": query, "results": results}


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "rebuild":
        print(f"indexed {rebuild()}")
    else:
        print(json.dumps(search(" ".join(sys.argv[1:])), ensure_ascii=False, indent=1)[:3000])
