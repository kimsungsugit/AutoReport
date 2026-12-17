"""설계문서 그림(SVG) 그리기 도우미. GreencoreMaster SW 설계문서 그림과 같은 모양을 낸다.

가로 900 흰 바탕, 맑은 고딕, 남색 테두리 상자. 새로 만들거나 바뀌는 것은 주황(kind="new"),
실패·비상 경로는 적갈색(kind="fail", color="red"), 통과는 초록, 선택·약한 연결은 회색 점선.

    from svg_fig import Fig
    f = Fig(900, 420)
    f.group(20, 20, 860, 180, "App · WPF")
    a = f.box(40, 60, 240, 80, "MainWindow", ["검사 실행 · 결과 표시"])
    b = f.box(330, 60, 240, 80, "TestEngine (신규)", ["단계 실행"], kind="new")
    f.arrow([a.right, b.left], label="Start()")
    f.save("images/fig01_architecture.svg")

좌표는 직접 정한다. 상자는 Box(x, y, w, h) 를 돌려주고 .left/.right/.top/.bottom/.center 로 화살표 끝점을 잡는다.
"""
from __future__ import annotations

import html
from dataclasses import dataclass
from pathlib import Path

FONT = "Malgun Gothic, 맑은 고딕, sans-serif"
INK, BODY, LINE, FRAME = "#1A1A2E", "#33475B", "#2C3E50", "#B8C2CC"
COLORS = {"navy": "#2C3E50", "red": "#A0453F", "orange": "#B86E00", "grey": "#8C99A6", "teal": "#1F6F8B", "green": "#2E7D4F"}
KINDS = {"normal": ("#F1F5F9", LINE), "new": ("#FFF4E0", "#B86E00"), "fail": ("#FBECEA", "#A0453F"),
         "pass": ("#E8F4EC", "#2E7D4F"), "ext": ("#FFFFFF", "#8C99A6"), "note": ("#FFFFFF", FRAME)}


@dataclass
class Box:
    x: float
    y: float
    w: float
    h: float

    @property
    def left(self): return (self.x, self.y + self.h / 2)
    @property
    def right(self): return (self.x + self.w, self.y + self.h / 2)
    @property
    def top(self): return (self.x + self.w / 2, self.y)
    @property
    def bottom(self): return (self.x + self.w / 2, self.y + self.h)
    @property
    def center(self): return (self.x + self.w / 2, self.y + self.h / 2)


def _t(x: float, y: float, text: str, size: float, fill: str, anchor: str = "middle", bold: bool = False) -> str:
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" text-anchor="{anchor}"'
            f' font-weight="{"bold" if bold else "normal"}">{html.escape(text)}</text>')


class Fig:
    def __init__(self, width: int = 900, height: int = 600):
        self.width, self.height, self.items = width, height, []

    def group(self, x, y, w, h, label: str = "", dashed: bool = False) -> Box:
        dash = ' stroke-dasharray="6 4"' if dashed else ""
        self.items.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="none" stroke="{FRAME}" stroke-width="1.4"{dash}/>')
        if label:
            self.items.append(_t(x + 16, y + 24, label, 14.5, LINE, "start", True))
        return Box(x, y, w, h)

    def box(self, x, y, w, h, title: str, lines: list[str] | None = None, kind: str = "normal") -> Box:
        fill, stroke = KINDS.get(kind, KINDS["normal"])
        dash = ' stroke-dasharray="6 4"' if kind == "ext" else ""
        self.items.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{fill}" stroke="{stroke}" stroke-width="1.6"{dash}/>')
        lines = lines or []
        block = 19 + 18 * len(lines)
        top = y + (h - block) / 2 + 14
        self.items.append(_t(x + w / 2, top, title, 15.0, INK, bold=True))
        for n, line in enumerate(lines):
            self.items.append(_t(x + w / 2, top + 22 + 18 * n, line, 12.5, BODY))
        return Box(x, y, w, h)

    def arrow(self, points, color: str = "navy", dashed: bool = False, label: str = "", both: bool = False):
        c = COLORS.get(color, color)
        key = next((k for k, v in COLORS.items() if v == c), "navy")
        pts = " ".join(f"{px:.1f},{py:.1f}" for px, py in points)
        dash = ' stroke-dasharray="6 4"' if dashed else ""
        start = f' marker-start="url(#ah-{key})"' if both else ""
        self.items.append(f'<polyline points="{pts}" fill="none" stroke="{c}" stroke-width="1.6"{dash}{start} marker-end="url(#ah-{key})"/>')
        if label:
            (x1, y1), (x2, y2) = points[len(points) // 2 - 1], points[len(points) // 2]
            self.items.append(_t((x1 + x2) / 2, (y1 + y2) / 2 - 6, label, 11.5, c))

    def text(self, x, y, text: str, size: float = 12.5, color: str = BODY, anchor: str = "start", bold: bool = False):
        self.items.append(_t(x, y, text, size, COLORS.get(color, color), anchor, bold))

    def svg(self) -> str:
        markers = "".join(f'<marker id="ah-{k}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
                          f'<path d="M0 0L10 5L0 10z" fill="{v}"/></marker>' for k, v in COLORS.items())
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.width}" height="{self.height}" viewBox="0 0 {self.width} {self.height}"'
                f' font-family="{FONT}"><defs>{markers}</defs><rect width="100%" height="100%" fill="#FFFFFF"/>' + "".join(self.items) + "</svg>")

    def save(self, path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(self.svg(), encoding="utf-8")
        return target
