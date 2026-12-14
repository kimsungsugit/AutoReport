"""design_system.py 의 CSS·글꼴로 Cloudflare 포털의 <head> 를 만든다 (CSS 단일 출처 유지).

사용: python scripts/build_portal_assets.py  → cloudflare/portal/src/head.js, app.js (킴스 허브 화면), icons.js (assets 의 아이콘)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))

from design_system import HUB_CSS, PORTAL_CSS, ops_head  # noqa: E402

TARGET = SCRIPTS_DIR.parent / "cloudflare" / "portal" / "src" / "head.js"
APP_TARGET = SCRIPTS_DIR.parent / "cloudflare" / "portal" / "src" / "app.js"
ICONS_TARGET = SCRIPTS_DIR.parent / "cloudflare" / "portal" / "src" / "icons.js"
ASSETS_DIR = SCRIPTS_DIR.parent / "cloudflare" / "portal" / "assets"
ICON_PNG_NAMES = ("icon-192.png", "icon-512.png", "icon-maskable-512.png", "apple-touch-icon.png")


def render_head_module() -> str:
    head = ops_head("업무 승인", HUB_CSS + PORTAL_CSS)
    return "// scripts/build_portal_assets.py 가 생성. 직접 고치지 말고 design_system.py 를 고친 뒤 다시 생성.\n" \
        f"export const HEAD = {json.dumps(head, ensure_ascii=False)};\n"


def render_app_module() -> str:
    from kims_app import render_app_html

    return "// scripts/build_portal_assets.py 가 생성. 직접 고치지 말고 scripts/kims_app.py·design_system.py 를 고친 뒤 다시 생성.\n" \
        f"export const APP_HTML = {json.dumps(render_app_html('cloud'), ensure_ascii=False)};\n"


def render_icons_module() -> str:
    import base64
    import re

    svg = (ASSETS_DIR / "icon.svg").read_text(encoding="utf-8")
    svg = re.sub(r"<metadata>.*?</metadata>", "", svg, flags=re.S).replace(' xmlns:c2pa="http://c2pa.org/manifest"', "")
    pngs = {name: base64.b64encode((ASSETS_DIR / name).read_bytes()).decode("ascii") for name in ICON_PNG_NAMES}
    return "// cloudflare/portal/assets/ 의 아이콘에서 생성 (scripts/build_portal_assets.py). 아이콘을 바꾸면 assets 를 고친 뒤 다시 생성.\n" \
        f"export const ICON_SVG = {json.dumps(svg.strip())};\n" \
        f"export const ICON_PNGS = {json.dumps(pngs, indent=1)};\n"


def _write(target: Path, content: str) -> None:
    if target.exists() and target.read_text(encoding="utf-8") == content:
        print(f"unchanged: {target}")
        return
    target.write_text(content, encoding="utf-8", newline="\n")
    print(f"wrote: {target}")


def main() -> int:
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    _write(TARGET, render_head_module())
    _write(APP_TARGET, render_app_module())
    _write(ICONS_TARGET, render_icons_module())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
