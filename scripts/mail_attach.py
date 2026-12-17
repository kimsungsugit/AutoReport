"""메일 첨부 저장·찾기·보내기 (2026-12-17 사용자 요청).

- 그룹웨어에서 메일을 열면 메일 확장이 첨부를 받아 POST /api/mails/attachment 로 보낸다(광고·알림 메일 빼고, 파일당 50MB까지).
  PC 의 `문서\\메일첨부\\YYYY-MM\\보낸사람_파일이름` 에 저장한다. 같은 파일(내용 해시)은 다시 저장하지 않는다.
- 확장이 PDF·워드·엑셀·파워포인트·한글(hwpx) 글자를 뽑아 보내면 reports/mail/attach_text 에 두고 PC 검색 색인(source "attach")에 넣는다.
- 허브 앱 메일 화면에 그 메일의 첨부가 보이고 PC 에서 연다. 챗 "… 파일 찾아줘" 는 이름·내용으로 찾고,
  "N번 열어줘"(PC), "N번 보내줘"(텔레그램, 요청할 때만, 20MB까지) 로 이어진다.
- 첨부 파일과 글자는 PC 밖으로 보내지 않는다(사람이 "보내줘"라고 한 파일만 텔레그램으로).
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
import sys
import threading
from datetime import date, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
INDEX_JSON = REPO_ROOT / "reports" / "mail" / "attachments.json"
TEXT_DIR = REPO_ROOT / "reports" / "mail" / "attach_text"
LAST_RESULTS = REPO_ROOT / "reports" / "mail" / "last_found.json"
ROOT_NAME = "메일첨부"
MAX_BYTES = 50 * 1024 * 1024
SEND_MAX_BYTES = 20 * 1024 * 1024
KEEP = 3000
_lock = threading.Lock()
_BAD = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')


def _sib(name: str):
    module = sys.modules.get(f"scripts.{name}") or sys.modules.get(name)
    if module is not None:
        return module
    import importlib

    return importlib.import_module(f"scripts.{name}" if __package__ == "scripts" else name)


def base_dir() -> Path:
    custom = os.environ.get("MAIL_ATTACH_DIR", "").strip()
    if custom:
        return Path(custom)
    home = Path.home()
    for cand in (home / "Documents", home / "OneDrive" / "문서", home / "OneDrive" / "Documents"):
        if cand.is_dir():
            return cand / ROOT_NAME
    return REPO_ROOT / "reports" / "mail" / ROOT_NAME


def safe_name(text: str, limit: int = 120) -> str:
    s = _BAD.sub(" ", str(text or "")).strip().strip(".")
    s = re.sub(r"\s+", " ", s)
    if len(s) > limit:
        stem, dot, ext = s.rpartition(".")
        s = (stem[: limit - len(ext) - 1] + "." + ext) if dot and len(ext) <= 8 else s[:limit]
    return s or "첨부"


def _sender_short(sender: str) -> str:
    s = str(sender or "").strip()
    name = s.split("<", 1)[0].strip().strip('"')
    if "@" in name:
        name = name.split("@", 1)[0]
    if not name and "<" in s:
        name = s.split("<", 1)[1].split("@", 1)[0]
    if not name and "@" in s:
        name = s.split("@", 1)[0]
    return safe_name(name, 20) if name else "보낸사람"


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().lower()


def load() -> list[dict[str, Any]]:
    try:
        data = json.loads(INDEX_JSON.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _save(items: list[dict[str, Any]]) -> None:
    INDEX_JSON.parent.mkdir(parents=True, exist_ok=True)
    tmp = INDEX_JSON.with_suffix(".tmp")
    tmp.write_text(json.dumps(items[-KEEP:], ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(INDEX_JSON)


def known(subject: str, sender: str, names: list[str]) -> dict[str, Any]:
    """이 메일(제목·보낸 사람)에서 이미 저장한 첨부 이름들."""
    _repair()
    subj, snd = _norm(subject), (_norm(_sender_short(sender)) if str(sender or "").strip() else "")
    wanted = {safe_name(n): str(n) for n in names or []}
    saved = set()
    for r in load():
        if _norm(r.get("subject")) != subj or (snd and _norm(_sender_short(r.get("sender"))) != snd) or not Path(r.get("path", "")).exists():
            continue
        for key in (r.get("name"), r.get("dom_name")):
            if key in wanted:
                saved.add(wanted[key])
    return {"ok": True, "saved": sorted(saved)}


def _mail_key(subject: str, sender: str) -> str:
    try:
        mails = _sib("mail_log").load().get("mails") or {}
    except Exception:
        return ""
    target = _norm(subject)
    found = [(k, m) for k, m in mails.items() if _norm(m.get("subject")) == target]
    if sender:
        s = _norm(sender)
        named = [(k, m) for k, m in found if _norm(m.get("from_email")) and _norm(m.get("from_email")) in s or (_norm(m.get("from_name")) and _norm(m.get("from_name")) in s)]
        found = named or found
    return max(found, key=lambda km: str(km[1].get("date") or ""))[0] if found else ""


def _mail_rec(key: str) -> dict[str, Any]:
    try:
        return dict((_sib("mail_log").load().get("mails") or {}).get(key) or {})
    except Exception:
        return {}


def _rec_sender(m: dict[str, Any]) -> str:
    name, email = str(m.get("from_name") or "").strip(), str(m.get("from_email") or "").strip()
    return f"{name} <{email}>" if name and email else (name or email)


def _repair() -> None:
    """확장이 보낸 사람을 못 읽어 "보낸사람_" 으로 저장된 첨부를 메일 기록의 보낸 사람으로 고친다(파일 이름도)."""
    items = load()
    changed = False
    for r in items:
        if str(r.get("sender") or "").strip() or not r.get("mail_key"):
            continue
        m = _mail_rec(r["mail_key"])
        sender = _rec_sender(m)
        if not sender:
            continue
        r["sender"] = sender
        r["date"] = r.get("date") or str(m.get("date") or "")[:19]
        old = Path(r.get("path", ""))
        if old.name.startswith("보낸사람_") and old.exists():
            new = old.with_name(f"{_sender_short(sender)}_{old.name[len('보낸사람_'):]}")
            if not new.exists():
                try:
                    old.rename(new)
                    for other in items:
                        if other.get("path") == str(old):
                            other["path"] = str(new)
                except OSError:
                    pass
        changed = True
    if changed:
        with _lock:
            _save(items)


def _month(when: str) -> str:
    m = re.search(r"(20\d\d)[-./년\s]*(\d{1,2})", str(when or ""))
    return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}" if m else date.today().strftime("%Y-%m")


def save(body: dict[str, Any]) -> dict[str, Any]:
    name = safe_name(body.get("name") or body.get("dom_name") or "")
    dom_name = safe_name(body.get("dom_name") or "") if body.get("dom_name") else ""
    try:
        data = base64.b64decode(str(body.get("b64") or ""), validate=False)
    except (ValueError, TypeError):
        return {"ok": False, "error": "파일 내용을 읽지 못했습니다"}
    if not data:
        return {"ok": False, "error": "빈 파일입니다"}
    if len(data) > MAX_BYTES:
        return {"ok": False, "error": "50MB 보다 커서 저장하지 않았습니다"}
    sha1 = hashlib.sha1(data).hexdigest()
    subject, sender, when = str(body.get("subject") or "")[:300], str(body.get("sender") or "")[:160], str(body.get("date") or "")[:40]
    key = _mail_key(subject, sender)
    if key and (not sender.strip() or not when.strip()):
        m = _mail_rec(key)
        sender = sender.strip() or _rec_sender(m)
        when = when.strip() or str(m.get("date") or "")[:19]
    with _lock:
        items = load()
        for r in items:
            if r.get("sha1") == sha1 and _norm(r.get("subject")) == _norm(subject) and Path(r.get("path", "")).exists():
                return {"ok": True, "dup": True, "id": r["id"], "path": r["path"]}
        folder = base_dir() / _month(when)
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"{_sender_short(sender)}_{name}"
        n = 2
        while target.exists():
            if hashlib.sha1(target.read_bytes()).hexdigest() == sha1:
                break
            stem, ext = os.path.splitext(f"{_sender_short(sender)}_{name}")
            target = folder / f"{stem} ({n}){ext}"
            n += 1
        if not target.exists():
            target.write_bytes(data)
        rid = secrets.token_hex(6)
        text = str(body.get("text") or "")[:300000]
        if text.strip():
            TEXT_DIR.mkdir(parents=True, exist_ok=True)
            (TEXT_DIR / f"{rid}.txt").write_text(text, encoding="utf-8")
        rec = {"id": rid, "name": name, "dom_name": dom_name, "path": str(target), "size": len(data), "sha1": sha1, "subject": subject, "sender": sender,
               "date": when, "mail_key": key, "mail_id": _sib("mail_actions").app_id(key) if key else "", "text": bool(text.strip()),
               "saved_at": datetime.now().isoformat(timespec="seconds")}
        items.append(rec)
        _save(items)
    try:
        threading.Thread(target=_sib("hub_search").rebuild, name="attach-reindex", daemon=True).start()
    except Exception:
        pass
    return {"ok": True, "id": rid, "path": str(target), "text": rec["text"]}


def get(rid: str) -> dict[str, Any] | None:
    return next((r for r in load() if r.get("id") == rid), None)


def text_of(rid: str) -> str:
    path = TEXT_DIR / f"{re.sub(r'[^0-9a-f]', '', str(rid))[:12]}.txt"
    try:
        return path.read_text(encoding="utf-8") if path.exists() else ""
    except OSError:
        return ""


def files_by_mail(mail_ids: list[str]) -> dict[str, list[dict[str, Any]]]:
    """여러 메일의 첨부를 한 번에(색인을 한 번만 읽는다). 앱 스냅샷용."""
    want, out = set(i for i in mail_ids if i), {}
    for r in load():
        mid = r.get("mail_id")
        if mid in want and Path(r.get("path", "")).exists():
            out.setdefault(mid, []).append({"id": r["id"], "name": r["name"], "size": r.get("size", 0), "text": r.get("text", False)})
    return out


def for_mail(mail_id: str) -> list[dict[str, Any]]:
    return [{"id": r["id"], "name": r["name"], "size": r.get("size", 0), "text": r.get("text", False)}
            for r in load() if mail_id and r.get("mail_id") == mail_id and Path(r.get("path", "")).exists()]


def search_rows() -> list[tuple]:
    """PC 검색 색인 줄: (source, ref, title, body, day, url). 본문 글자는 앞 20000자."""
    rows = []
    for r in load():
        if not Path(r.get("path", "")).exists():
            continue
        body = f"{r.get('sender', '')} · {r.get('subject', '')}\n{text_of(r['id'])[:20000] if r.get('text') else ''}"
        rows.append(("attach", r["id"], r["name"], body, str(r.get("saved_at") or "")[:10], ""))
    return rows


def _open_path(path: str) -> bool:
    if os.name != "nt":
        return False
    os.startfile(path)  # type: ignore[attr-defined]
    return True


def open_file(rid: str) -> dict[str, Any]:
    r = get(rid)
    if not r or not Path(r["path"]).exists():
        return {"ok": False, "error": "파일을 찾지 못했습니다"}
    if not _open_path(r["path"]):
        return {"ok": False, "error": "Windows PC 에서만 열 수 있습니다", "path": r["path"]}
    return {"ok": True, "message": f"PC에서 열었습니다: {r['name']}"}


# --- 챗: 찾기 → N번 열기·보내기 -------------------------------------------------------

FIND_RE = re.compile(r"^(?P<q>.+?)\s*(?:파일|첨부|문서|자료)?\s*(?:을|를)?\s*(?:찾아\s*줘|찾아\s*봐|찾아\s*주세요|어디\s*있(?:어|지|나요)?|검색해\s*줘)\s*[?？.]?$")
FOLDER_LABELS = {"Downloads": "다운로드", "Documents": "문서", "Desktop": "바탕 화면"}
FILE_HINT = re.compile(r"(파일|첨부|문서|자료|도면|견적서|보고서|사양서|엑셀|excel|pdf|ppt|hwp|xlsx|docx|zip|bin|hex)", re.I)
PICK_RE = re.compile(r"^\s*(?P<n>\d{1,2})\s*번\s*(?:파일\s*)?(?:을|를)?\s*(?P<act>열어|보내|줘|전송|요약)")


def _remember(via: str, items: list[dict[str, Any]]) -> None:
    try:
        data = json.loads(LAST_RESULTS.read_text(encoding="utf-8")) if LAST_RESULTS.exists() else {}
    except (OSError, ValueError):
        data = {}
    data[via] = {"at": datetime.now().isoformat(timespec="seconds"), "items": items[:12]}
    LAST_RESULTS.parent.mkdir(parents=True, exist_ok=True)
    LAST_RESULTS.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def _recall(via: str) -> list[dict[str, Any]]:
    try:
        return list((json.loads(LAST_RESULTS.read_text(encoding="utf-8")).get(via) or {}).get("items") or [])
    except (OSError, ValueError):
        return []


def _path_of(item: dict[str, Any]) -> str:
    if item.get("source") == "attach":
        r = get(item.get("ref", ""))
        return r["path"] if r else ""
    if item.get("source") == "file":
        try:
            f = next((x for x in _sib("app_data").folder_files(wait=False) or [] if x.get("id") == item.get("ref")), None)
            return str(f.get("path") or "") if f else ""
        except Exception:
            return ""
    return ""


def _keywords(q: str) -> str:
    words = [w for w in re.split(r"\s+", q.strip()) if w]
    stop = {"내", "제", "그", "그거", "관련", "관련된", "있던", "있는", "받은", "온", "메일", "메일에", "메일로", "첨부", "첨부된", "파일", "문서", "자료", "좀", "나온"}
    out = []
    for w in words:
        if len(w) >= 4:
            w = re.sub(r"(에서|으로|에게|이랑|하고|까지|부터)$", "", w)
        if len(w) >= 3:
            w = re.sub(r"(을|를|은|는|에|로|랑|도|이|가|의)$", "", w)
        if w and w not in stop:
            out.append(w)
    return " ".join(out[:5])


def find_reply(text: str, via: str = "hub") -> str | None:
    """"그린코어 견적 파일 찾아줘" → 메일 첨부·PC 파일을 이름·내용으로 찾아 번호 목록. 해당 없으면 None."""
    m = FIND_RE.match(str(text or "").strip())
    if not m or not FILE_HINT.search(text):
        return None
    terms = _keywords(m.group("q"))
    if not terms:
        return "무엇을 찾을지 낱말을 같이 써 주세요. 예: \"그린코어 견적 파일 찾아줘\""
    search = _sib("hub_search").search
    res = search(terms, 10, ["attach", "file"])
    if not res["results"] and " " in terms:
        res = search(terms.split()[0], 10, ["attach", "file"])
    items, seen = [], set()
    ordered = sorted(res["results"], key=lambda r: r["source"] != "attach")
    for r in ordered:
        path = _path_of(r)
        if not path or os.path.normcase(path) in seen:
            continue
        seen.add(os.path.normcase(path))
        items.append({"source": r["source"], "ref": r["ref"], "title": r["title"], "date": r.get("date", ""), "snippet": r.get("snippet", ""), "path": path})
    _remember(via, items)
    if not items:
        return None
    lines = [f"\"{terms}\" 파일 {len(items)}개"]
    for i, it in enumerate(items, 1):
        r = get(it["ref"]) if it["source"] == "attach" else None
        folder = Path(it["path"]).parent.name
        where = (f"메일 첨부 · {_sender_short(r.get('sender'))} · {r.get('subject', '')[:40]}" if r
                 else f"PC · {FOLDER_LABELS.get(folder, folder)}")
        lines.append(f"{i}. {it['title']} ({where})")
        snip = str(it.get("snippet") or "").strip() if r else ""
        if snip and snip != it["title"][: len(snip)]:
            lines.append(f"   └ {snip[:80]}")
    lines.append("\"1번 열어줘\"라고 하면 PC 에서 엽니다. \"1번 요약해줘\"는 Claude AI 요약." if via == "hub"
                 else "\"1번 보내줘\"라고 하면 텔레그램으로 보냅니다(20MB까지). \"1번 요약해줘\"는 Claude AI 요약.")
    return "\n".join(lines)


def pick_reply(text: str, via: str = "hub") -> str | None:
    m = PICK_RE.match(str(text or "").strip())
    if not m:
        return None
    items = _recall(via)
    if not items:
        return None
    n = int(m.group("n"))
    if not 1 <= n <= len(items):
        return f"{n}번은 없습니다. 1~{len(items)}번 중에서 골라 주세요."
    it = items[n - 1]
    path = Path(it.get("path") or "")
    if not path.exists():
        return "그 파일이 PC에서 없어졌습니다. 다시 찾아 주세요."
    if m.group("act") == "요약":
        fid = _file_id(path)
        if not fid:
            return "그 파일은 허브 파일 목록에 없어 요약하지 못합니다. 킴스 허브 › 파일에서 찾아 [AI 요약]을 눌러 주세요."
        res = _sib("file_view").request_summary(fid, via=via)
        return res.get("message") or res.get("error") or "요약을 맡기지 못했습니다"
    if m.group("act") == "열어":
        if via != "hub":
            return f"폰에서는 \"{n}번 보내줘\"라고 하면 텔레그램으로 받습니다. PC 에서 열려면 킴스 허브 챗에서 같은 말을 해 주세요."
        if not _open_path(str(path)):
            return f"Windows PC 에서만 열 수 있습니다: {path}"
        return f"PC에서 열었습니다: {path.name}"
    if via == "hub":
        return f"PC 화면에서는 \"{n}번 열어줘\"라고 해 주세요. 파일 위치: {path}"
    size = path.stat().st_size
    if size > SEND_MAX_BYTES:
        return f"{path.name} 는 {size / 1048576:.1f}MB 라 텔레그램으로 보내지 않습니다(20MB까지). PC에서 열어 보세요."
    res = send_to_telegram(path)
    return f"텔레그램으로 보냈습니다: {path.name}" if res.get("ok") else f"보내지 못했습니다: {res.get('error', '')}"


def _file_id(path: Path) -> str:
    """찾은 파일의 허브 id (저장된 첨부 a-<id> · 문서 기록부 r-<id> · 내 폴더 파일) — AI 요약용."""
    target = str(path).lower()
    rec = next((r for r in load() if str(r.get("path") or "").lower() == target), None)
    if rec:
        return "a-" + rec["id"]
    data = _sib("app_data")
    for f in (data.registry_files() + data.folder_files()):
        if str(f.get("path") or "").lower() == target:
            return str(f["id"])
    return ""


def send_to_telegram(path: Path) -> dict[str, Any]:
    try:
        ps = _sib("portal_sync")
        cfg = ps.portal_config()
        if not cfg.get("enabled"):
            return {"ok": False, "error": "폰 포털 설정이 없습니다"}
        b64 = base64.b64encode(_sib("pc_files").read_bytes(path, limit=SEND_MAX_BYTES)[0]).decode("ascii")
        return ps._post(cfg, "/api/pc/telegram/document", {"name": path.name[:120], "b64": b64, "caption": path.name[:200]}, timeout=180)
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:120]}"}
