"""산출물 Markdown → HTML (문서용 A4, 발표용 16:9 슬라이드).

- render_doc(title, md, meta, base_dir): 목차가 붙은 문서 HTML. 인쇄하면 A4 쪽으로 나뉜다.
  한 줄짜리 `![그림 1 제목](images/fig01_x.svg)` 는 base_dir 기준 파일을 HTML 안에 넣는다(SVG 는 그대로, PNG·JPG 는 data URI).
  그래서 HTML 한 파일만 열거나 인쇄해도 그림이 보인다.
- render_slides(md): `---` 로 나눈 덩어리 하나가 슬라이드 한 장(16:9). 인쇄하면 한 장씩 나뉘고,
  slides_outline(md) 는 같은 내용을 PPT 로 옮기기 쉬운 JSON(제목·요점·표·노트)으로 준다. PPT 파일은 만들지 않는다.
CSS 는 design_system.DOC_CSS / SLIDE_CSS 하나에서 온다.
"""
from __future__ import annotations

import base64
import html
import json
import re
from pathlib import Path
from typing import Any

INLINE_CODE = re.compile(r"`([^`]+)`")
BOLD = re.compile(r"\*\*([^*]+)\*\*")
ITALIC = re.compile(r"(?<![*\w])\*([^*\n]+)\*(?![*\w])")
LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
FIGURE = re.compile(r"^!\[([^\]]*)\]\(([^)\s]+)\)$")
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}
FIGURE_MAX_BYTES = 4 * 1024 * 1024


def _clean_svg(text: str) -> str:
    text = re.sub(r"<\?xml[^>]*\?>|<!DOCTYPE[^>]*>|<!--.*?-->", "", text, flags=re.S)
    text = re.sub(r"<(script|foreignObject)\b.*?</\1\s*>", "", text, flags=re.S | re.I)
    text = re.sub(r"\s+on[a-z]+\s*=\s*(\"[^\"]*\"|'[^']*')", "", text, flags=re.I)
    text = re.sub(r"(href\s*=\s*[\"'])\s*javascript:[^\"']*", r"\1#", text, flags=re.I)
    return text.strip()


def figure(alt: str, src: str, base_dir: Path | None = None) -> str:
    caption = f"<figcaption>{inline(alt)}</figcaption>" if alt.strip() else ""
    if re.match(r"^https?://", src):
        return f'<figure class="doc-fig"><img src="{html.escape(src)}" alt="{html.escape(alt)}" loading="lazy">{caption}</figure>'
    body = ""
    if base_dir is not None:
        root = Path(base_dir).resolve()
        target = (root / src).resolve()
        if root in target.parents and target.is_file() and target.stat().st_size <= FIGURE_MAX_BYTES:
            suffix = target.suffix.lower()
            if suffix == ".svg":
                svg = _clean_svg(target.read_text(encoding="utf-8", errors="replace"))
                if svg.lstrip().startswith("<svg"):
                    body = svg.replace("<svg", f'<svg role="img" aria-label="{html.escape(alt)}"', 1)
            elif suffix in IMAGE_TYPES:
                data = base64.b64encode(target.read_bytes()).decode("ascii")
                body = f'<img src="data:{IMAGE_TYPES[suffix]};base64,{data}" alt="{html.escape(alt)}">'
    if not body:
        return f'<figure class="doc-fig doc-fig-missing"><div>그림 파일 없음: {html.escape(src)}</div>{caption}</figure>'
    return f'<figure class="doc-fig">{body}{caption}</figure>'


def inline(text: str) -> str:
    out = html.escape(text, quote=False)
    out = INLINE_CODE.sub(lambda m: f"<code>{m.group(1)}</code>", out)
    out = BOLD.sub(r"<strong>\1</strong>", out)
    out = ITALIC.sub(r"<em>\1</em>", out)
    out = LINK.sub(lambda m: f'<a href="{html.escape(m.group(2))}">{m.group(1)}</a>', out)
    return out


def _slug(text: str, used: set[str]) -> str:
    base = re.sub(r"[^\w가-힣-]+", "-", text).strip("-").lower() or "sec"
    slug, n = base, 2
    while slug in used:
        slug, n = f"{base}-{n}", n + 1
    used.add(slug)
    return slug


def _table(rows: list[str]) -> str:
    cells = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
    if len(cells) >= 2 and all(re.fullmatch(r":?-{2,}:?", c) for c in cells[1]):
        head, body = cells[0], cells[2:]
    else:
        head, body = [], cells
    out = ["<table>"]
    if head:
        out.append("<thead><tr>" + "".join(f"<th>{inline(c)}</th>" for c in head) + "</tr></thead>")
    out.append("<tbody>" + "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in body) + "</tbody></table>")
    return "".join(out)


def _strip_comments(md: str) -> str:
    parts = re.split(r"(^```.*?^```[^\n]*$)", md, flags=re.S | re.M)
    return "".join(part if n % 2 else re.sub(r"<!--.*?-->[ \t]*\n?", "", part, flags=re.S) for n, part in enumerate(parts))


def md_to_html(md: str, toc: list[tuple[int, str, str]] | None = None, base_dir: Path | None = None) -> str:
    lines = _strip_comments(md.replace("\r\n", "\n")).split("\n")
    out: list[str] = []
    used: set[str] = set()
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if stripped.startswith("```"):
            code = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            out.append("<pre><code>" + html.escape("\n".join(code)) + "</code></pre>")
            i += 1
            continue
        fig = FIGURE.match(stripped)
        if fig:
            out.append(figure(fig.group(1), fig.group(2), base_dir))
            i += 1
            continue
        m = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if m:
            level, text = len(m.group(1)), m.group(2).strip()
            slug = _slug(text, used)
            if toc is not None and level in (2, 3):
                toc.append((level, text, slug))
            out.append(f'<h{level} id="{slug}">{inline(text)}</h{level}>')
            i += 1
            continue
        if re.fullmatch(r"(-{3,}|\*{3,})", stripped):
            out.append("<hr>")
            i += 1
            continue
        if stripped.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(lines[i])
                i += 1
            out.append(_table(rows))
            continue
        if stripped.startswith(">"):
            quote = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                quote.append(lines[i].strip()[1:].strip())
                i += 1
            out.append("<blockquote>" + "<br>".join(inline(q) for q in quote) + "</blockquote>")
            continue
        if re.match(r"^\s*([-*]|\d+[.)])\s+", line):
            ordered = bool(re.match(r"^\s*\d+[.)]\s+", line))
            tag = "ol" if ordered else "ul"
            out.append(f"<{tag}>")
            while i < len(lines) and re.match(r"^\s*([-*]|\d+[.)])\s+", lines[i]):
                item = re.sub(r"^\s*([-*]|\d+[.)])\s+", "", lines[i])
                nested = lines[i].startswith(("  ", "\t"))
                box = re.match(r"^\[( |x|X)\]\s+(.*)$", item)
                text = (("☑ " if box.group(1).lower() == "x" else "☐ ") + box.group(2)) if box else item
                out.append(f'<li{" class=sub" if nested else ""}>{inline(text)}</li>')
                i += 1
            out.append(f"</{tag}>")
            continue
        if not stripped:
            i += 1
            continue
        para = [stripped]
        i += 1
        while i < len(lines) and lines[i].strip() and not re.match(r"^(#{1,4}\s|```|\||>|!\[|\s*([-*]|\d+[.)])\s+|-{3,}$)", lines[i].strip()):
            para.append(lines[i].strip())
            i += 1
        out.append("<p>" + "<br>".join(inline(p) for p in para) + "</p>")
    return "\n".join(out)


def _page(title: str, css: str, body: str) -> str:
    return ("<!doctype html>\n<html lang=\"ko\">\n<head>\n<meta charset=\"utf-8\">\n<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
            f"<title>{html.escape(title)}</title>\n<style>\n{css}\n</style>\n</head>\n{body}\n</html>\n")


def render_doc(title: str, md: str, meta: str = "", base_dir: Path | None = None) -> str:
    from design_system import DOC_CSS

    toc: list[tuple[int, str, str]] = []
    body_md = re.sub(r"^#\s+.*\n?", "", md.lstrip(), count=1) if md.lstrip().startswith("# ") else md
    content = md_to_html(body_md, toc, base_dir)
    toc_html = "".join(f'<li class="toc-{lvl}"><a href="#{slug}">{inline(text)}</a></li>' for lvl, text, slug in toc)
    body = (f'<body class="doc-body"><main class="doc"><header class="doc-head"><h1>{inline(title)}</h1>'
            f'<p class="doc-meta">{html.escape(meta)}</p></header>'
            + (f'<nav class="doc-toc" aria-label="목차"><h2>목차</h2><ol>{toc_html}</ol></nav>' if toc else "")
            + f'<article class="doc-content">{content}</article></main></body>')
    return _page(title, DOC_CSS, body)


def split_slides(md: str) -> list[str]:
    chunks, cur = [], []
    for line in md.replace("\r\n", "\n").split("\n"):
        if re.fullmatch(r"-{3,}", line.strip()):
            chunks.append("\n".join(cur).strip())
            cur = []
        else:
            cur.append(line)
    chunks.append("\n".join(cur).strip())
    return [c for c in chunks if c]


def slides_outline(md: str) -> list[dict[str, Any]]:
    outline = []
    for n, chunk in enumerate(split_slides(md)):
        lines = chunk.split("\n")
        title, bullets, notes, table, body = "", [], [], [], []
        for line in lines:
            s = line.strip()
            if not title and re.match(r"^#{1,2}\s+", s):
                title = re.sub(r"^#{1,2}\s+", "", s)
            elif re.match(r"^(>\s*)?노트\s*[:：]", s):
                notes.append(re.sub(r"^(>\s*)?노트\s*[:：]\s*", "", s))
            elif s.startswith("|"):
                if not re.fullmatch(r"\|?\s*:?-{2,}.*", s):
                    table.append([c.strip() for c in s.strip("|").split("|")])
            elif re.match(r"^\s*([-*]|\d+[.)])\s+", line):
                bullets.append({"text": re.sub(r"^\s*([-*]|\d+[.)])\s+", "", line), "level": 1 if line.startswith(("  ", "\t")) else 0})
            elif s:
                body.append(s)
        outline.append({"n": n + 1, "kind": "title" if n == 0 else "content", "title": title, "subtitle": " ".join(body) if n == 0 else "",
                        "text": body if n else [], "bullets": bullets, "table": table, "notes": " ".join(notes)})
    return outline


def render_slides(title: str, md: str, base_dir: Path | None = None) -> str:
    from design_system import SLIDE_CSS

    sections = []
    chunks = split_slides(md)
    for n, chunk in enumerate(chunks):
        notes = [re.sub(r"^(>\s*)?노트\s*[:：]\s*", "", l.strip()) for l in chunk.split("\n") if re.match(r"^(>\s*)?노트\s*[:：]", l.strip())]
        visible = "\n".join(l for l in chunk.split("\n") if not re.match(r"^(>\s*)?노트\s*[:：]", l.strip()))
        cls = "slide slide--title" if n == 0 else "slide"
        sections.append(f'<section class="{cls}" data-n="{n + 1}"><div class="slide-inner">{md_to_html(visible, None, base_dir)}</div>'
                        f'<footer class="slide-foot"><span>{html.escape(title)}</span><span>{n + 1} / {len(chunks)}</span></footer>'
                        + (f'<aside class="slide-notes">노트: {html.escape(" ".join(notes))}</aside>' if notes else "") + "</section>")
    outline = json.dumps(slides_outline(md), ensure_ascii=False).replace("</", "<\\/")
    body = (f'<body class="slides-body"><main class="slides">{"".join(sections)}</main>'
            f'<script type="application/json" id="slides-outline">{outline}</script></body>')
    return _page(title, SLIDE_CSS, body)
