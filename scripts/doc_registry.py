"""문서 기록부: 직접 쓴 문서, Claude 가 쓴 문서, 함께 쓴 문서의 경로·수정 날짜·수정 히스토리.

- register(): 도구가 문서를 쓰거나 고칠 때 부른다(by="claude").
- scan(): 기록된 문서를 다시 읽어 내용이 바뀌었으면 사람이 고친 것으로 히스토리에 남긴다(by="me").
  Claude 가 만든 문서를 사람이 고치면 author 가 "together" 가 된다.
- 바뀔 때마다 그 시점 사본을 reports/docs/history/<id>/ 에 둔다(텍스트 문서, 2MB 이하).
"""
from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import shutil
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = REPO_ROOT / "reports" / "docs"
REGISTRY_JSON = DOCS_DIR / "registry.json"
HISTORY_DIR = DOCS_DIR / "history"
TEXT_SUFFIXES = {".md", ".txt", ".json", ".html", ".csv"}
MAX_SNAPSHOT = 2 * 1024 * 1024
AUTHORS = ("me", "claude", "together")
_lock = threading.Lock()


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def doc_id(path: Path) -> str:
    return hashlib.sha1(str(path.resolve()).lower().encode("utf-8")).hexdigest()[:12]


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load() -> dict[str, Any]:
    try:
        data = json.loads(REGISTRY_JSON.read_text(encoding="utf-8"))
        return data if isinstance(data.get("docs"), dict) else {"docs": {}}
    except (OSError, json.JSONDecodeError):
        return {"docs": {}}


def _save(data: dict[str, Any]) -> None:
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    tmp = REGISTRY_JSON.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, REGISTRY_JSON)


def _snapshot(entry: dict[str, Any], path: Path, stamp: str) -> str:
    if path.suffix.lower() not in TEXT_SUFFIXES or path.stat().st_size > MAX_SNAPSHOT:
        return ""
    target_dir = HISTORY_DIR / entry["id"]
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / (f"{len(entry.get('history') or []):03d}_" + re.sub(r"[^0-9T]", "", stamp) + path.suffix.lower())
    shutil.copy2(path, target)
    return str(target.relative_to(REPO_ROOT)).replace("\\", "/")


def _line_change(old_snapshot: str, path: Path) -> tuple[int, int]:
    if not old_snapshot or path.suffix.lower() not in TEXT_SUFFIXES:
        return 0, 0
    try:
        old = (REPO_ROOT / old_snapshot).read_text(encoding="utf-8", errors="replace").splitlines()
        new = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return 0, 0
    added = removed = 0
    for line in difflib.unified_diff(old, new, lineterm="", n=0):
        if line.startswith("+") and not line.startswith("+++"):
            added += 1
        elif line.startswith("-") and not line.startswith("---"):
            removed += 1
    return added, removed


def _record(data: dict[str, Any], path: Path, *, by: str, title: str = "", kind: str = "", note: str = "",
            cloud_url: str = "", author: str = "") -> dict[str, Any] | None:
    path = path.resolve()
    if not path.is_file():
        return None
    key = doc_id(path)
    stamp = _now()
    entry = data["docs"].get(key)
    digest = _digest(path)
    if entry is None:
        entry = {"id": key, "title": title or path.stem, "kind": kind or "other", "author": author or ("me" if by == "me" else "claude"),
                 "local_path": str(path), "cloud_url": cloud_url, "created_at": stamp, "updated_at": stamp, "history": []}
        data["docs"][key] = entry
        action = "생성" if by == "claude" else "등록"
    else:
        if title:
            entry["title"] = title
        if kind:
            entry["kind"] = kind
        if cloud_url:
            entry["cloud_url"] = cloud_url
        if entry["history"] and entry["history"][-1].get("sha256") == digest:
            return entry
        action = "수정"
        if by == "me" and entry.get("author") == "claude":
            entry["author"] = "together"
        elif by == "claude" and entry.get("author") == "me":
            entry["author"] = "together"
    previous = entry["history"][-1].get("snapshot", "") if entry["history"] else ""
    added, removed = _line_change(previous, path)
    entry["history"].append({"at": stamp, "by": by, "action": action, "note": note[:200], "sha256": digest,
                             "size": path.stat().st_size, "added": added, "removed": removed,
                             "snapshot": _snapshot(entry, path, stamp)})
    entry["history"] = entry["history"][-100:]
    entry["updated_at"] = stamp
    return entry


def register(path: str | Path, *, by: str = "claude", title: str = "", kind: str = "", note: str = "",
             cloud_url: str = "", author: str = "") -> dict[str, Any] | None:
    with _lock:
        data = load()
        entry = _record(data, Path(path), by=by, title=title, kind=kind, note=note, cloud_url=cloud_url, author=author)
        _save(data)
        return entry


def set_cloud_url(identifier: str, url: str) -> bool:
    with _lock:
        data = load()
        entry = data["docs"].get(identifier)
        if not entry:
            return False
        entry["cloud_url"] = url[:500]
        _save(data)
        return True


def scan() -> list[str]:
    changed = []
    with _lock:
        data = load()
        for entry in list(data["docs"].values()):
            path = Path(entry["local_path"])
            if not path.is_file():
                if not entry.get("missing"):
                    entry["missing"] = True
                    entry["history"].append({"at": _now(), "by": "me", "action": "삭제됨", "note": "", "sha256": ""})
                    changed.append(entry["id"])
                continue
            entry.pop("missing", None)
            last = entry["history"][-1].get("sha256") if entry["history"] else ""
            if _digest(path) != last:
                _record(data, path, by="me", note="파일이 직접 수정됨")
                changed.append(entry["id"])
        if changed:
            _save(data)
    return changed


def listing(limit: int = 30) -> list[dict[str, Any]]:
    docs = sorted(load()["docs"].values(), key=lambda e: e.get("updated_at", ""), reverse=True)[:limit]
    return [{k: e.get(k) for k in ("id", "title", "kind", "author", "local_path", "cloud_url", "created_at", "updated_at", "missing")}
            | {"versions": len(e.get("history") or []), "last": (e.get("history") or [{}])[-1]} for e in docs]


def history(identifier: str) -> dict[str, Any] | None:
    return load()["docs"].get(identifier)


def snapshot_text(identifier: str, index: int) -> str | None:
    entry = history(identifier)
    if not entry or not (0 <= index < len(entry["history"])):
        return None
    rel = entry["history"][index].get("snapshot") or ""
    target = (REPO_ROOT / rel).resolve()
    if not rel or HISTORY_DIR.resolve() not in target.parents or not target.is_file():
        return None
    return target.read_text(encoding="utf-8", errors="replace")


if __name__ == "__main__":
    print(json.dumps({"changed": scan()}, ensure_ascii=False))
