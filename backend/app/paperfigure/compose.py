"""그림 계획 → 캔버스에 놓은 레이어와 연결. 논문마다 단계 수 · 갈래 · 값 · 비교가 달라 구성도 달라진다.

위: 만드는 순서(한 줄이면 네 칸씩 접고, 갈래가 있으면 갈래마다 한 줄). 아래 왼쪽: 구조와 값. 아래 오른쪽: 비교.
"""

from __future__ import annotations

import re
from functools import lru_cache

from app.imageedit import pathdata
from app.paperfigure import draw
from app.paperfigure.plan import Node, Plan

WIDTH, MARGIN = 2000, 70
PER_ROW = 4
RADIUS = 104
DARK, GRAY, ACCENT = "#1c2430", "#5d6875", "#2b5c8a"
FONT = "arial"
TITLE = "Scene title"  # 장면 제목 글자의 이름: 화면의 장면 목록이 이 글자를 이름으로 쓴다
NUMBER = "Step number"  # 단계 번호 글자의 이름: 순서를 바꿔도 번호는 자리에 남는다
NAMES = {"cluster": "Nanoclusters", "sphere": "Spherical seed", "octahedron": "Octahedron", "cube": "Cube", "rod": "Rod",
         "rhombic_dodecahedron": "Rhombic dodecahedron", "cuboctahedron": "Cuboctahedron"}


ELEMENTS = "Al|Au|Ag|Pd|Pt|Cu|Na|Cl|Br|Si|Ti|Fe|Co|Ni|Zn|Mg|Ca|Li|Cs|Pb|Sn|Se|Te|Mo|In|Ga|As|H|N|O|C|S|P|F|I|K|B|W"
FORMULA = re.compile(rf"(?<![A-Za-z0-9-])(?:(?:{ELEMENTS})\d*){{2,}}(?![A-Za-z0-9])")
LOW = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")


def chemical(text: str) -> str:
    """HAuCl4 → HAuCl₄ (원소 기호로만 된 낱말의 숫자)."""
    return FORMULA.sub(lambda m: m.group(0).translate(LOW), text)


@lru_cache(maxsize=4)
def _font_file(bold: bool) -> str:
    from app.imageedit.render import _face_path

    return _face_path(FONT, bold, False)


@lru_cache(maxsize=4096)
def text_width(text: str, bold: bool) -> float:
    """글자 폭(글자 크기에 대한 비율). 내보내기와 같은 글꼴로 잰다."""
    from matplotlib.font_manager import get_font

    face = get_font(_font_file(bold))
    face.set_size(100, 72)
    low = sum(1 for c in text if c in "₀₁₂₃₄₅₆₇₈₉")
    face.set_text("".join(c for c in text if c not in "₀₁₂₃₄₅₆₇₈₉"), 0)
    return face.get_width_height()[0] / 64 / 100 + low * 0.39


def wrap(text: str, size: float, width: float, bold: bool = False, lines: int = 2) -> list[str]:
    """낱말 단위로 줄 나누기. 줄 수를 넘으면 마지막 줄 끝에 …"""
    out, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if line and text_width(trial, bold) * size > width:
            out.append(line)
            line = word
        else:
            line = trial
    out.append(line)
    if len(out) > lines:
        last = out[lines - 1]
        while last and text_width(last + " …", bold) * size > width:
            last = last.rsplit(" ", 1)[0] if " " in last else last[:-1]
        out = [*out[:lines - 1], last.rstrip(",;:") + " …"]
    return [t for t in out if t]


class Board(draw.Sheet):
    def __init__(self):
        super().__init__()
        self.scenes: list[dict] = []
        self.scene: dict | None = None

    def add(self, kind: str, name: str = "", **rest) -> str:
        made = super().add(kind, name, **rest)
        if self.scene:
            self.layers[-1]["scene"] = self.scene["id"]
        return made

    def open(self, id_: str, name: str, kind: str, x: float, y: float, w: float, h: float, chain: bool = False) -> None:
        """지금부터 놓는 요소는 이 장면의 것."""
        self.scene = {"id": id_, "name": name[:120], "kind": kind, "x": round(x, 1), "y": round(y, 1), "w": round(w, 1), "h": round(h, 1), "chain": chain, "arts": []}
        self.scenes.append(self.scene)

    def close(self, bottom: float | None = None) -> None:
        if self.scene and bottom is not None:
            self.scene["h"] = round(bottom - self.scene["y"], 1)
        self.scene = None

    def art(self, structure: dict, **a) -> str:
        """장면 속 그림을 그리고, 장면만 다시 그릴 수 있게 쓴 값을 남긴다."""
        self.scene["arts"].append({k: v for k, v in a.items() if v is not None})
        return draw.art(self, structure, a)

    def text(self, text: str, x: float, y: float, size: float, color: str = DARK, bold: bool = False, align: str = "left", italic: bool = False, name: str = "") -> str:
        text = chemical(text)
        if align != "left":
            x -= text_width(text, bold) * size * (0.5 if align == "center" else 1)
        return self.add("text", name, text=text[:500], x=round(x, 1), y=round(y, 1), size=size, color=color, bold=bold, italic=italic, font=FONT)

    def box_of(self, layer_id: str) -> tuple[float, float, float, float]:
        layer = next(one for one in self.layers if one["id"] == layer_id)
        points = [(n[i], n[i + 1]) for _, n in pathdata.parse(layer["d"]) for i in range(0, len(n), 2)]
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        pad = layer["width"] / 2
        return min(xs) - pad, min(ys) - pad, max(xs) - min(xs) + 2 * pad, max(ys) - min(ys) + 2 * pad

    def arrow(self, points: list[tuple[float, float]], start: str | None, end: str) -> None:
        """꺾인 길은 선으로, 마지막 구간만 화살표로. 양 끝은 그림에 연결해 그림을 옮기면 따라온다."""
        self.group = f"arrow{len(self.layers)}" if len(points) > 2 else None
        if len(points) > 2:
            self.path("M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in points[:-1]), None, ACCENT, 5, "Arrow path")
        (x1, y1), (x2, y2) = points[-2:]
        made = self.add("arrow", "", x1=x1, y1=y1, x2=x2, y2=y2, color=ACCENT, width=5, head=24)
        self.group = None
        for which, target, (x, y) in (("start", start if len(points) == 2 else None, (x1, y1)), ("end", end, (x2, y2))):
            if target:
                bx, by, bw, bh = self.box_of(target)
                self.links.append({"id": f"k{len(self.links) + 1}", "from": made, "to": target, "end": which,
                                   "fx": round((x - bx) / bw, 4), "fy": round((y - by) / bh, 4), "mode": "follow"})


def _cell(b: Board, plan: Plan, node: Node, cx: float, top: float, width: float) -> tuple[str, float]:
    """단계 한 칸. (그림 윤곽 id, 그림 가운데 y)"""
    hand = plan.structure["handedness"]
    made_of_parts = plan.structure["model"] == "composed"
    title = wrap(node.title, 23, width - 70, True)
    b.add("ellipse", f"Step {node.index + 1}", x=cx - width / 2 + 6, y=top, w=38, h=38, color=ACCENT, width=0, fill=ACCENT)
    b.text(str(node.index + 1), cx - width / 2 + 25, top + 7, 22, "#ffffff", True, "center", name=NUMBER)
    for k, line in enumerate(title):
        b.text(line, cx - width / 2 + 54, top + 5 + k * 28, 23, DARK, True, name=TITLE)
    cy = top + 78 + RADIUS + 12
    kind = "" if made_of_parts else NAMES.get(node.look.shape or "", "") if node.look.shape != "subject" else plan.structure["model"].replace("_", " ")
    look = node.look
    first = b.art(plan.structure, group=f"step{node.index + 1}", name=f"{look.metal} {kind}".strip() if kind else "", x=cx, y=cy, r=RADIUS, shape=look.shape,
                  metal=None if made_of_parts else look.metal, shell=look.shell, porous=look.porous, cavity=look.cavity, seed=look.seed,
                  vessel="tube" if look.tube else look.apparatus, parts=list(look.parts), hand=hand)
    y = cy + RADIUS + 26
    if node.size:
        b.text(node.size, cx, y, 23, ACCENT, True, "center")
        y += 32
    for line in wrap(", ".join(node.chemicals), 20, width - 60, lines=2) if node.chemicals else []:
        b.text(line, cx, y, 20, DARK, align="center")
        y += 26
    tail = " · ".join([*node.settings, *([f"p. {node.page}"] if node.page else [])])
    if tail:
        b.text(tail, cx, y, 19, GRAY, align="center")
    return first, cy


def _lanes(nodes: list[Node]) -> dict[int, tuple[int, int]]:
    """단계 → (칸, 줄). 갈래마다 줄 하나, 칸은 앞 단계 다음."""
    at: dict[int, tuple[int, int]] = {}
    for n in nodes:
        col = max((at[i][0] + 1 for i in n.inputs), default=0)
        lane = at[n.inputs[0]][1] if n.inputs else max((v[1] + 1 for v in at.values()), default=0)
        while (col, lane) in at.values():
            lane += 1
        at[n.index] = (col, lane)
    return at


def _steps(b: Board, plan: Plan, top: float) -> float:
    nodes = plan.nodes
    if not nodes:
        return top
    b.text("How it is made", MARGIN, top, 30, ACCENT, True)
    top += 62
    at = _lanes(nodes)
    cols = max(c for c, _ in at.values()) + 1
    branched = max(lane for _, lane in at.values()) > 0 and cols <= 5
    if not branched:
        per = PER_ROW if len(nodes) != 5 and len(nodes) != 6 and len(nodes) != 9 else 3 if len(nodes) != 5 else 5
        at = {n.index: (i % per, i // per) for i, n in enumerate(nodes)}
        cols = min(per, len(nodes))
    width = min((WIDTH - 2 * MARGIN) / cols, 560)
    left = (WIDTH - width * cols) / 2
    row = 2 * RADIUS + 236
    spot = {}
    for n in nodes:
        col, lane = at[n.index]
        cx = left + width * (col + 0.5)
        b.open(f"scene_step{n.index + 1}", n.title, "step", cx - width / 2, top + lane * row - 10, width, row - 24, chain=not branched)
        spot[n.index] = (cx, *_cell(b, plan, n, cx, top + lane * row, width))
        b.close()
    reach = RADIUS + 26
    for n in nodes:
        x2, target, y2 = spot[n.index]
        for k, i in enumerate(n.inputs if branched else [p.index for p in nodes[:nodes.index(n)][-1:]]):
            x1, source, y1 = spot[i]
            if abs(y1 - y2) < 1:
                points = [(x1 + reach, y1), (x2 - reach, y2)]
            elif branched:
                mid = (x1 + x2) / 2 - (44 if y1 > y2 else 22)  # 다음 칸의 번호 동그라미 왼쪽으로
                points = [(x1 + reach, y1), (mid, y1), (mid, y2), (x2 - reach, y2)]
            else:  # 다음 줄로: 오른쪽 바깥 → 줄 사이 → 왼쪽 바깥
                right, start, between = left + width * cols - 14, left - 14, y2 - RADIUS - 108
                points = [(x1 + reach, y1), (right, y1), (right, between), (start, between), (start, y2), (x2 - reach, y2)]
            b.arrow(points, source, target)
    return top + (max(lane for _, lane in at.values()) + 1) * row


def _structure(b: Board, plan: Plan, x: float, top: float, width: float) -> float:
    b.open("scene_structure", "Structure", "structure", x, top, width, 400)
    b.text("Structure", x, top, 30, ACCENT, True, name=TITLE)
    r, cx, cy = 178, x + 205, top + 280
    if plan.structure["model"] == "composed":
        return _assembled(b, plan, x, top, width, r, cx, cy)
    b.art(plan.structure, group="structure", name=f"{plan.structure['material']} {plan.structure['model'].replace('_', ' ')}", x=cx, y=cy, r=r, shape="subject",
          metal=plan.structure["material"], hand=plan.structure["handedness"])
    edge = next((c for c in plan.callouts if c.label == "Edge length"), None)
    if edge:
        b.add("arrow", "Edge length", x1=cx - r, y1=cy + r + 34, x2=cx + r, y2=cy + r + 34, color=DARK, width=3, head=16, both=True)
        b.text(edge.value, cx, cy + r + 46, 25, DARK, True, "center")
    tx, y = x + 440, top + 92
    for c in plan.callouts:
        b.text(c.value, tx, y, 27, DARK, True)
        b.text(c.label + (f" · p. {c.page}" if c.page else ""), tx, y + 34, 19, GRAY)
        y += 72
    if any(c.estimated for c in plan.callouts):
        for line in wrap("≈ measured from a figure using its scale bar", 17, width - 450, lines=2):
            b.text(line, tx, y + 4, 17, GRAY, italic=True)
            y += 22
    b.close(max(y, cy + r + 90))
    return max(y, cy + r + 90)


def _assembled(b: Board, plan: Plan, x: float, top: float, width: float, r: float, cx: float, cy: float) -> float:
    """부품으로 조립한 구조: 그림 · 부품 이름표(색과 물질) · 논문에 적힌 값."""
    show = plan.structure.get("show") or [p["id"] for p in plan.structure["parts"]]
    built = draw.built_of(plan.structure, tuple(show), fine=88)
    b.art(plan.structure, group="structure", x=cx, y=cy, r=r, alone=True, parts=list(show), hand=plan.structure["handedness"])
    tx, y = x + 440, top + 92
    for role, _, _ in built.parts:
        look = built.look(role)
        b.add("rect", look["label"], x=tx, y=y + 3, w=26, h=26, color=GRAY, width=1, fill=draw.vz.ramp(look["color"], 0.55))
        lines = wrap(look["label"] + (f" ({look['material']})" if look["material"] and look["material"].lower() not in look["label"].lower() else ""), 22, width - 490, lines=2)
        for line in lines:
            b.text(line, tx + 40, y + 2, 22, DARK)
            y += 28
        y += 10
    y = max(y + 12, cy + r + 34)
    columns, slot = 3, width / 3
    for k, c in enumerate(plan.callouts):
        px, py = x + slot * (k % columns), y + 80 * (k // columns)
        b.text(c.value, px, py, 25, DARK, True)
        b.text(wrap(c.label + (f" · p. {c.page}" if c.page else ""), 18, slot - 16, lines=1)[0], px, py + 32, 18, GRAY)
    y += 80 * -(-len(plan.callouts) // columns)
    if any(c.estimated for c in plan.callouts):
        b.text("≈ measured from a figure using its scale bar", x, y, 17, GRAY, italic=True)
        y += 24
    b.close(y)
    return y


def _comparisons(b: Board, plan: Plan, x: float, top: float, width: float) -> float:
    y = top
    for n, (title, note, samples) in enumerate(plan.comparisons, 1):
        b.open(f"scene_compare{n}", title or "Comparison", "comparison", x, y, width, 300)
        b.text(title, x, y, 30, ACCENT, True, name=TITLE)
        y += 42
        for line in wrap(note, 20, width, lines=2):
            b.text(line, x, y, 20, GRAY)
            y += 26
        sizes = [s.size for s in samples]
        slot = min(width / len(samples), 300)
        biggest = min(slot * 0.44, 120)
        scaled = all(sizes)
        made = None
        if plan.structure["model"] == "composed":
            show = plan.structure.get("show")
            show = show or [p["id"] for p in plan.structure["parts"]]
            made = [draw.built_of(plan.structure, tuple(show), s.handedness, s.values, s.material) for s in samples]
            frames = [draw.vz.frame_of(one) for one in made]
            scaled = any(s.values for s in samples)
        base = y + 24 + 2 * biggest
        for k, s in enumerate(samples):
            r = biggest * (s.size / max(sizes) if scaled and s.size else 0.9)
            cx = x + slot * (k + 0.5)
            group = f"cmp{n}_{k + 1}"
            if made:
                b.art(plan.structure, group=group, name=s.label[:60], x=cx, y=base - biggest, r=biggest * 0.9, half=max(f[1] for f in frames),
                      parts=list(show), hand=s.handedness, values=s.values, metal=s.material)
                b.text(s.label, cx, base + 14, 24, DARK, True, "center")
                continue
            b.art(plan.structure, group=group, name=s.label[:60], x=cx, y=base - r, r=r, shape="subject", metal=s.metal, hand=s.handedness)
            b.text(s.label, cx, base + 14, 24, DARK, True, "center")
        y = base + 62
        if scaled:
            b.text("Drawn to relative scale", x, y, 17, GRAY, italic=True)
            y += 28
        b.close(y)
        y += 34
    return y


def compose(plan: Plan) -> dict:
    """{layers, links, width, height}."""
    b = Board()
    y = 46
    for line in wrap(plan.title, 42, WIDTH - 2 * MARGIN, True):
        b.text(line, MARGIN, y, 42, DARK, True)
        y += 52
    if plan.reference:
        b.text(wrap(plan.reference, 21, WIDTH - 2 * MARGIN, lines=1)[0], MARGIN, y, 21, GRAY, italic=True)
        y += 34
    y = _steps(b, plan, y + 26) + 6
    b.add("line", "Divider", x1=MARGIN, y1=y, x2=WIDTH - MARGIN, y2=y, color="#d5dbe1", width=2)
    y += 34
    half = 860
    bottom = _structure(b, plan, MARGIN, y, half)
    if plan.comparisons:
        bottom = max(bottom, _comparisons(b, plan, MARGIN + half + 60, y, WIDTH - 2 * MARGIN - half - 60))
    b.text("Schematic drawn from the text of the paper. Steps are not drawn to scale.", MARGIN, bottom + 22, 18, GRAY, italic=True)
    return {"layers": b.layers, "links": b.links, "scenes": b.scenes, "width": WIDTH, "height": int(bottom + 72)}
