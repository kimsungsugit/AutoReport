"""파일 AI 요약 · 폰에서 보기 (2026-12-17).

- [AI 요약] 버튼: PC 가 파일을 읽어(클라우디움 문서는 Release_claude 의 클라우디움 워커로, scripts/pc_files.py)
  글자를 뽑아 두고, Claude 작업 대기열(file_summary)에 맡긴다. 평일 8:40·12:40·17:40 Claude 예약 작업이 요약을 쓴다.
  파일 내용은 Gemini 로 보내지 않는다(대신 처리 없음).
- [폰에서 보기] 버튼: 폰이 요청하면 PC 가 파일을 읽어 문서 모양 HTML(글자 + 그림 파일은 그림 그대로 + AI 요약)로
  포털에 올린다(/api/pc/doc, key "file/<id>"). 폰은 로그인한 사람만 /hub/file/<id> 로 본다. 최근 PUBLISH_KEEP 개만 남긴다.
- 대상은 허브 '파일' 목록(내 폴더 파일 id, 문서 기록부 r-<id>)과 저장된 메일 첨부(a-<id>)뿐. 경로는 받지 않는다.
"""
from __future__ import annotations

import base64
import hashlib
import html
import importlib
import json
import re
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent
AI_DIR = REPO_ROOT / "reports" / "file_ai"
INDEX_JSON = AI_DIR / "index.json"
ID_RE = re.compile(r"^(?:[0-9a-f]{12}|r-[A-Za-z0-9_-]{1,40}|a-[0-9a-f]{12}|m-[0-9a-f]{12})$")
TEXT_MAX = 80_000
VIEW_TEXT_MAX = 300_000
SUMMARY_SHOW = 4000
IMG_EXT = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}
IMG_MAX = 1_100_000
PAGE_MAX = 1_600_000
PUBLISH_KEEP = 30
RUN_TIMES = ((8, 40), (12, 40), (17, 40))
_lock = threading.Lock()


def _sib(name: str):
    module = sys.modules.get(f"scripts.{name}") or sys.modules.get(name)
    if module is not None:
        return module
    if __package__ == "scripts":
        return importlib.import_module(f"scripts.{name}")
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    return importlib.import_module(name)


def _tools():
    mcp_dir = str(SCRIPTS_DIR / "mcp")
    if mcp_dir not in sys.path:
        sys.path.insert(0, mcp_dir)
    return importlib.import_module("hub_tools")


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def load() -> dict[str, Any]:
    try:
        data = json.loads(INDEX_JSON.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(data: dict[str, Any]) -> None:
    AI_DIR.mkdir(parents=True, exist_ok=True)
    tmp = INDEX_JSON.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(INDEX_JSON)


def next_run(now: datetime | None = None) -> str:
    """다음 Claude 예약 작업 시각(평일 8:40·12:40·17:40)을 사람 말로."""
    now = now or datetime.now()
    for days in range(0, 8):
        day = (now + timedelta(days=days)).date()
        if day.weekday() >= 5:
            continue
        for h, m in RUN_TIMES:
            at = datetime(day.year, day.month, day.day, h, m)
            if at > now:
                label = "오늘" if days == 0 else "내일" if days == 1 else "월요일" if day.weekday() == 0 else f"{day.month}/{day.day}"
                return f"{label} {h:02d}:{m:02d}"
    return "다음 평일"


# --- 파일 찾기 ·읽기 ---------------------------------------------------------------

def resolve(fid: str) -> dict[str, Any] | None:
    fid = str(fid or "").strip()
    if not ID_RE.match(fid):
        return None
    if fid.startswith("m-"):
        note, audio = _sib("meeting_notes").find(fid[2:])
        if not note:
            return None
        st = note.stat()
        return {"id": fid, "name": note.name, "title": note.stem, "path": str(note), "where": "회의록", "size": st.st_size,
                "modified": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"), "audio": str(audio) if audio else ""}
    if fid.startswith("a-"):
        rec = _sib("mail_attach").get(fid[2:])
        if not rec:
            return None
        return {"id": fid, "name": rec.get("name") or Path(rec["path"]).name, "path": rec["path"], "rid": rec["id"],
                "where": "메일 첨부", "size": rec.get("size", 0), "modified": rec.get("saved_at") or rec.get("date") or ""}
    data = _sib("app_data")
    pool = data.registry_files() if fid.startswith("r-") else data.folder_files(wait=True)
    f = next((x for x in pool if x.get("id") == fid), None)
    if not f or not f.get("path"):
        return None
    return {"id": fid, "name": Path(f["path"]).name, "title": f.get("title", ""), "path": f["path"], "where": f.get("folder") or "",
            "size": f.get("size", 0), "modified": f.get("modified", "")}


def read_bytes(info: dict[str, Any], limit: int = 50 * 1024 * 1024) -> bytes:
    return _sib("pc_files").read_bytes(info["path"], limit=limit)[0]


def read_text(info: dict[str, Any]) -> str:
    if info.get("rid"):
        saved = _sib("mail_attach").text_of(info["rid"])
        if saved and saved.strip():
            return saved
    return _tools().text_from_bytes(info["name"], read_bytes(info))


# --- AI 요약 ---------------------------------------------------------------------

def request_summary(fid: str, via: str = "hub") -> dict[str, Any]:
    info = resolve(fid)
    if not info:
        return {"ok": False, "error": "그 파일을 찾지 못했습니다 (허브 파일 목록이나 저장된 메일 첨부만 요약합니다)"}
    try:
        text = read_text(info).strip()
    except FileNotFoundError:
        return {"ok": False, "error": "파일이 PC에 없습니다"}
    except Exception as exc:
        return {"ok": False, "error": f"읽지 못했습니다: {str(exc)[:200]}"}
    if len(re.sub(r"\s+", "", text)) < 20:
        return {"ok": False, "error": "글자가 거의 없어 요약할 수 없습니다 (스캔 이미지일 수 있습니다)"}
    digest = hashlib.sha1(text.encode("utf-8")).hexdigest()
    key = digest[:12]
    folder = AI_DIR / key
    out = folder / "summary.md"
    with _lock:
        index = load()
        cur = index.get(fid) or {}
        if cur.get("sha1") == digest and cur.get("status") == "pending":
            return {"ok": True, "status": "pending", "message": f"이미 맡겨 두었습니다. Claude가 {next_run()}쯤 요약합니다."}
        if cur.get("status") == "pending" and cur.get("job"):
            _safe(lambda: _sib("claude_jobs").complete(cur["job"], by="pc", note="파일 내용이 바뀌어 새로 맡김", status="skipped"), None)
        folder.mkdir(parents=True, exist_ok=True)
        entry = {"name": info["name"], "sha1": digest, "key": key, "chars": len(text), "cut": len(text) > TEXT_MAX,
                 "requested_at": _now(), "via": via, "status": "pending", "notified": False}
        if out.is_file() and out.stat().st_size > 20:
            entry.update(status="done", done_at=_now(), notified=True)
            index[fid] = entry
            _save(index)
            return {"ok": True, "status": "done", "message": "같은 내용의 요약이 이미 있습니다."}
        (folder / "text.txt").write_text(text[:TEXT_MAX], encoding="utf-8")
        job = _sib("claude_jobs").enqueue("file_summary", key, {
            "fid": fid, "name": info["name"], "where": info.get("where", ""), "text_file": str(folder / "text.txt"),
            "out": str(out), "chars": len(text), "cut": len(text) > TEXT_MAX}, fallback_hours=72)
        entry["job"] = job.get("id", "")
        index[fid] = entry
        _save(index)
    return {"ok": True, "status": "pending", "message": f"Claude에게 맡겼습니다. {next_run()} Claude 작업 때 요약합니다."}


def _summary_path(entry: dict[str, Any]) -> Path:
    return AI_DIR / str(entry.get("key") or "x") / "summary.md"


def summary_text(entry: dict[str, Any]) -> str:
    try:
        return _summary_path(entry).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def poll(notify: Callable[[str, str], None] | None = None) -> int:
    """맡긴 요약이 써졌는지 본다. 다 된 것은 한 번 알린다."""
    done = 0
    with _lock:
        index = load()
        jobs = {j.get("id"): j for j in _safe(lambda: _sib("claude_jobs").load(), [])}
        changed = False
        for fid, e in index.items():
            if e.get("status") != "pending":
                continue
            if _summary_path(e).is_file() and _summary_path(e).stat().st_size > 20:
                e.update(status="done", done_at=_now())
                changed = True
                done += 1
            elif (jobs.get(e.get("job")) or {}).get("status") == "skipped":
                e.update(status="failed", error=str((jobs[e["job"]].get("note") or "Claude가 요약하지 못했습니다"))[:200])
                changed = True
        todo = [(fid, e) for fid, e in index.items() if e.get("status") == "done" and not e.get("notified")]
        for _, e in todo:
            e["notified"] = True
            changed = True
        if changed:
            _save(index)
    send = notify or (lambda t, m: _sib("prep_work").notify(t, m))
    for _, e in todo:
        first = next((ln.strip(" -") for ln in summary_text(e).splitlines()[1:] if ln.strip() and not ln.startswith("#")), "")
        _safe(lambda: send("AI 요약이 끝났습니다", f"{e.get('name')}\n{first[:200]}\n킴스 허브 › 파일에서 볼 수 있습니다."), None)
    return done


def _safe(fn: Callable[[], Any], default: Any) -> Any:
    try:
        return fn()
    except Exception:
        return default


def annotate(items: list[dict[str, Any]], prefix: str = "") -> None:
    """스냅샷의 파일·첨부 목록에 ai(요약 상태·내용)와 view(폰 보기 올림) 를 붙인다."""
    index = load()
    nxt = next_run()
    for f in items:
        e = index.get(prefix + str(f.get("id") or ""))
        if not e:
            continue
        ai = {"status": e.get("status"), "at": e.get("done_at") or e.get("requested_at", "")}
        if e.get("status") == "done":
            ai["text"] = summary_text(e)[:SUMMARY_SHOW]
        elif e.get("status") == "pending":
            ai["next"] = nxt
        elif e.get("error"):
            ai["error"] = e["error"]
        if e.get("status"):
            f["ai"] = ai
        if e.get("view_at"):
            f["view"] = e["view_at"]


# --- 폰에서 보기 ------------------------------------------------------------------

def _xlsx_md(text: str) -> str:
    out = []
    for line in text.splitlines():
        if "\t" in line:
            cells = [c.replace("|", "\\|").strip() for c in line.split("\t")]
            if not out or not out[-1].startswith("|"):
                out += ["| " + " | ".join(cells) + " |", "|" + " --- |" * len(cells)]
            else:
                out.append("| " + " | ".join(cells) + " |")
        else:
            out.append(line)
    return "\n".join(out)


def render_page(info: dict[str, Any], data: bytes | None, text: str, summary: str = "") -> str:
    doc_html = _sib("doc_html")
    meta = " · ".join(x for x in [info.get("where") or "", str(info.get("modified") or "").replace("T", " ")[:16],
                                  f"{max(1, int(info.get('size') or 0) // 1024)} KB" if info.get("size") else "",
                                  f"PC에서 읽은 시각 {_now().replace('T', ' ')[:16]}"] if x)
    parts = []
    if summary.strip():
        body = re.sub(r"^#\s+.*\n?", "", summary.strip(), count=1)
        parts.append("## AI 요약 (Claude)\n\n" + re.sub(r"^## ", "### ", body, flags=re.M))
    ext = Path(info["name"]).suffix.lower()
    if str(info.get("id") or "").startswith("m-"):
        first = text.splitlines()[0] if text else ""
        title = re.sub(r"^#\s*", "", first).strip() or info["name"]
        return doc_html.render_doc(title, re.sub(r"^#\s+.*\n?", "", text[:VIEW_TEXT_MAX], count=1), meta)
    if data is not None and ext in IMG_EXT:
        b64 = base64.b64encode(data).decode("ascii")
        img = f'<figure class="doc-fig"><img alt="{html.escape(info["name"])}" src="data:{IMG_EXT[ext]};base64,{b64}" style="max-width:100%"></figure>'
        md = "\n\n".join(parts + ["## 그림"])
        page = doc_html.render_doc(info["name"], md, meta)
        return page.replace("</article>", img + "</article>", 1)
    body_text = text[:VIEW_TEXT_MAX]
    if ext == ".xlsx":
        body_text = _xlsx_md(body_text)
    elif ext not in (".md", ".pptx", ".pdf", ".xlsx"):
        body_text = re.sub(r"^(#{1,6})\s", r"\\\1 ", body_text, flags=re.M)
    cut = f"\n\n(앞 {VIEW_TEXT_MAX // 1000}천 자만 보입니다. 전체는 PC에서 여세요.)" if len(text) > VIEW_TEXT_MAX else ""
    parts.append("## 내용 (글자만)\n\n원본의 모양·그림은 빠지고 글자만 보입니다.\n\n" + body_text + cut)
    return doc_html.render_doc(info["name"], "\n\n".join(parts), meta)


def publish_view(fid: str, cfg: dict[str, Any], post: Callable[..., dict[str, Any]]) -> dict[str, Any]:
    info = resolve(fid)
    if not info:
        return {"ok": False, "error": "그 파일을 찾지 못했습니다"}
    ext = Path(info["name"]).suffix.lower()
    data = None
    text = ""
    try:
        if ext in IMG_EXT:
            data = read_bytes(info, limit=IMG_MAX)
        else:
            text = read_text(info)
    except Exception as exc:
        return {"ok": False, "error": f"읽지 못했습니다: {str(exc)[:200]}"}
    entry = load().get(fid) or {}
    page = render_page(info, data, text, summary_text(entry) if entry.get("status") == "done" else "")
    if len(page.encode("utf-8")) > PAGE_MAX:
        return {"ok": False, "error": "파일이 너무 커서 폰으로 올리지 못했습니다. PC에서 열어 주세요"}
    res = post(cfg, "/api/pc/doc", {"key": "file/" + fid, "html": page}, timeout=60)
    if not res.get("ok"):
        return {"ok": False, "error": str(res.get("error") or "포털에 올리지 못했습니다")}
    with _lock:
        index = load()
        e = index.setdefault(fid, {"name": info["name"]})
        e["view_at"] = _now()
        e["view_ts"] = time.time()
        published = sorted((k for k, v in index.items() if v.get("view_at")), key=lambda k: index[k].get("view_ts", 0), reverse=True)
        drop = published[PUBLISH_KEEP:]
        for k in drop:
            index[k].pop("view_at", None)
        _save(index)
    if drop:
        _safe(lambda: post(cfg, "/api/pc/doc", {"keep_files": ["file/" + k for k in published[:PUBLISH_KEEP]]}, timeout=30), None)
    return {"ok": True, "name": info["name"]}


def handle_phone(req: dict[str, Any], cfg: dict[str, Any], post: Callable[..., dict[str, Any]]) -> dict[str, Any]:
    fid = str(req.get("id") or "")
    act = str(req.get("act") or "")
    note = _sib("prep_work").notify
    if act == "summary":
        res = request_summary(fid, via="phone")
        note("AI 요약 요청" if res.get("ok") else "AI 요약을 맡기지 못했습니다", res.get("message") or res.get("error") or "")
        return res
    if act == "audio":
        info = resolve(fid)
        audio = Path(info.get("audio") or "") if info else None
        if not audio or not audio.is_file():
            note("녹음 파일이 없습니다", (info or {}).get("title") or fid)
            return {"ok": False, "error": "녹음 파일이 없습니다"}
        res = _sib("mail_attach").send_to_telegram(audio) if audio.stat().st_size <= 20 * 1024 * 1024 else {
            "ok": False, "error": f"녹음이 {audio.stat().st_size // 1048576}MB라 텔레그램으로 보낼 수 없습니다(20MB까지). 폰 녹음 폴더의 원본이나 PC 허브 › 회의에서 들으세요"}
        if not res.get("ok"):
            note("녹음을 보내지 못했습니다", str(res.get("error") or ""))
        return res
    if act == "view":
        res = publish_view(fid, cfg, post)
        if res.get("ok"):
            note("폰에서 볼 준비가 됐습니다", f"{res['name']}\n킴스 허브 › 파일에서 [폰에서 보기]를 누르세요.")
        else:
            note("폰에 올리지 못했습니다", res.get("error", ""))
        return res
    return {"ok": False, "error": "알 수 없는 요청"}


def handle_hub(body: dict[str, Any]) -> dict[str, Any]:
    act = str((body or {}).get("act") or "")
    fid = str((body or {}).get("id") or "")
    if act == "summary":
        return request_summary(fid, via="hub")
    return {"ok": False, "error": "PC에서는 파일을 바로 여세요"}


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["summary", "poll", "list"])
    ap.add_argument("id", nargs="?", default="")
    a = ap.parse_args()
    if a.cmd == "summary":
        print(json.dumps(request_summary(a.id, via="cli"), ensure_ascii=False))
    elif a.cmd == "poll":
        print(poll())
    else:
        print(json.dumps(load(), ensure_ascii=False, indent=1))
