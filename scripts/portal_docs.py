"""개발 문서를 폰에서 보게 포털(Cloudflare)에 올린다 (2026-12-17 사용자 요청).

- 승인된 개발 산출물 HTML(`reports/dev/<id>/docs/*.html`: 요구사항 분석서·계획서·설계문서·매뉴얼·발표)과
  준비함에서 승인을 기다리는 개발 문서 초안(`/hub/prep/<id>/doc/<n>` 과 같은 그림 포함 HTML)을 올린다.
- 폰 킴스 허브(로그인한 사람만)에서 PC 와 같은 주소 `/hub/dev/<id>/<파일>`, `/hub/prep/<id>/doc/<n>` 로 연다.
- 코드·코드 변경안·메일 본문·요구사항 원문(input/)은 올리지 않는다. 바뀐 문서만(내용 해시) 올리고, 없어진 문서는 포털에서 지운다.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Callable

REPO_ROOT = Path(__file__).resolve().parent.parent
SENT_JSON = REPO_ROOT / "reports" / "portal" / "docs_sent.json"
MAX_HTML = 1_800_000
PER_RUN = 8
KEY_RE = re.compile(r"^(dev/[0-9a-f]{12}/[^/\\]{1,80}\.html|prep/[0-9a-f]{12}/doc/\d{1,2})$")


def _sib(name: str):
    module = sys.modules.get(f"scripts.{name}") or sys.modules.get(name)
    if module is not None:
        return module
    import importlib

    return importlib.import_module(f"scripts.{name}" if __package__ == "scripts" else name)


def collect() -> list[dict[str, str]]:
    """올릴 문서: [{key, html}]."""
    out: list[dict[str, str]] = []
    dev = _sib("dev_flow")
    for project in dev.projects():
        folder = dev.project_dir(project["id"]) / "docs"
        for base in dev.DOC_FILE.values():
            path = folder / f"{base}.html"
            if path.is_file():
                out.append({"key": f"dev/{project['id']}/{base}.html", "html": path.read_text(encoding="utf-8", errors="replace")})
    prep = _sib("prep_work")
    render = _sib("hub_routes").render_prep_doc
    for item in prep.load():
        if not str(item.get("kind", "")).startswith("dev_") or item.get("status") not in ("review", "approved"):
            continue
        for i, f in enumerate(item.get("files") or []):
            if str(f.get("path", "")).lower().endswith(".md"):
                try:
                    page = render(item["id"], i)
                except Exception:
                    page = None
                if page:
                    out.append({"key": f"prep/{item['id']}/doc/{i}", "html": page})
    return [d for d in out if KEY_RE.match(d["key"])]


def _read_sent() -> dict[str, str]:
    try:
        data = json.loads(SENT_JSON.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_sent(sent: dict[str, str]) -> None:
    SENT_JSON.parent.mkdir(parents=True, exist_ok=True)
    SENT_JSON.write_text(json.dumps(sent, ensure_ascii=False, indent=1), encoding="utf-8")


def sync(cfg: dict[str, Any], post: Callable[..., dict[str, Any]]) -> dict[str, int]:
    docs = collect()
    sent = _read_sent()
    uploaded = 0
    for d in docs:
        if uploaded >= PER_RUN:
            break
        digest = hashlib.sha1(d["html"].encode("utf-8")).hexdigest()
        if sent.get(d["key"]) == digest or len(d["html"].encode("utf-8")) > MAX_HTML:
            continue
        try:
            res = post(cfg, "/api/pc/doc", {"key": d["key"], "html": d["html"]}, timeout=60)
        except Exception:
            break
        if res.get("ok"):
            sent[d["key"]] = digest
            uploaded += 1
    keys = {d["key"] for d in docs}
    removed = [k for k in sent if k not in keys]
    if removed or uploaded:
        try:
            res = post(cfg, "/api/pc/doc", {"keep": sorted(k for k in sent if k in keys)}, timeout=30)
        except Exception:
            res = {}
        if res.get("ok"):
            for k in removed:
                sent.pop(k, None)
        _write_sent(sent)
    return {"uploaded": uploaded, "removed": len(removed)}
