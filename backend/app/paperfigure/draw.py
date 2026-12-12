"""그림 계획의 모습 하나 → 편집 레이어들(모두 패스 · 동그라미라 조각마다 고칠 수 있다)."""

from __future__ import annotations

from functools import lru_cache

import numpy as np

from app.chiral import builders, optics
from app.chiral.router import BuildIn
from app.paperfigure import apparatus
from app.paperfigure import vectorize as vz
from app.paperfigure.plan import Look

GLASS, GLASS_EDGE, LIQUID, INK = "#cfe1ee", "#7f9fb8", "#e3eef6", "#3b4450"
METAL = {"Cu": "#c9764a"}
DETAIL = 72  # 구조를 만들 격자 칸 수(그림에는 이 정도면 충분)


def metal_color(name: str) -> str:
    """금속의 실제 색. 흰색에 가까우면(은) 흰 종이에서도 보이게 조금 어둡게, 푸른 기를 살짝 준다."""
    color = optics.conductor(name)["srgb"] if name in optics.FILES else METAL.get(name, "#b9bec6")
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    if min(r, g, b) > 225:
        r, g, b = round(r * 0.84), round(g * 0.87), round(b * 0.91)
    return f"#{r:02x}{g:02x}{b:02x}"


@lru_cache(maxsize=32)
def _subject(key: tuple, view: tuple[float, float] | None = None) -> tuple[vz.Piece, ...]:
    raw = dict(key)
    probe = BuildIn.model_validate({"structure": {"model": raw["model"]}}).structure
    keep = {k: v for k, v in raw.items() if k in type(probe).model_fields}
    if raw["model"] == "helicoid":
        keep.update(shell_thickness=0, core="filled", resolution=DETAIL)
    structure = BuildIn.model_validate({"structure": {**keep, "handedness": "right"}}).structure
    return tuple(vz.structure(builders.build(structure), *(view or ())))


def subject(structure: dict, hand: str, view: tuple[float, float] | None = None) -> list[vz.Piece]:
    """주인공 구조. 왼손은 오른손 그림의 거울상(정확히 뒤집힌 모양)."""
    pieces = _subject(tuple(sorted((k, v) for k, v in structure.items() if k != "handedness" and not isinstance(v, (dict, list)))), view)
    if hand == "right":
        return list(pieces)
    return [vz.Piece([loop[::-1] * [-1, 1] for loop in p.loops], p.tone, p.outline) for p in pieces]


@lru_cache(maxsize=64)
def _built(key: str):
    return builders.build(BuildIn.model_validate_json(key).structure)


def built_of(structure: dict, show: tuple[str, ...] | None = None, hand: str | None = None, values: dict | None = None, material: str | None = None, fine: int = 56):
    """조립 구조(부품 일부만 · 손잡이나 값을 바꿔서)를 만든 것. fine = 격자 칸 수(크게 그릴 때만 촘촘히)."""
    import json

    from app.composed.schema import Composed
    from app.composed.variants import changed

    raw = {**changed(Composed.model_validate(structure), hand, values=values, material=material, among=show), "resolution": fine}
    if show is not None:
        raw["show"] = list(show)
    return _built(json.dumps({"structure": raw}, sort_keys=True))


class Sheet:
    """레이어를 쌓는 종이. 번호를 붙이고, 묶음마다 바깥 윤곽(첫 조각)을 기억해 화살표를 이을 수 있게 한다."""

    def __init__(self):
        self.layers: list[dict] = []
        self.links: list[dict] = []
        self.group: str | None = None
        self._n = 0

    def add(self, kind: str, name: str = "", **rest) -> str:
        self._n += 1
        layer = {"id": f"p{self._n}", "kind": kind, "name": name[:60], "group": self.group, **rest}
        self.layers.append(layer)
        return layer["id"]

    def path(self, d: str, fill: str | None, color: str = INK, width: float = 0, name: str = "", **rest) -> str:
        return self.add("path", name, d=d, fill=fill, color=color, width=width, **rest)

    def pieces(self, pieces: list[vz.Piece], x: float, y: float, r: float, color: str, name: str) -> str:
        first = ""
        for i, p in enumerate(pieces):
            if not p.loops:
                continue
            made = self.path(vz.path_d(p.loops, x, y, r), vz.ramp(color, p.tone), vz.ramp(color, 0.0), 1.6 if p.outline else 0, name if i == 0 or not name else f"{name} – shade {i + 1}")
            first = first or made
        return first


def assembly(sheet: Sheet, built, x: float, y: float, r: float, frame=None, name: str = "", view: tuple[float, float] | None = None) -> str:
    """조립 구조를 부품마다 자기 색 조각으로. 돌려주는 값은 가장 넓은 부품의 윤곽(화살표가 붙는 곳)."""
    best, widest = "", -1.0
    for picture in vz.assembly(built, frame, *(view or ())):
        look = picture.look
        label = look["label"] or name
        first = ""
        for i, p in enumerate(picture.pieces):
            made = sheet.path(vz.path_d(p.loops, x, y, r), vz.ramp(look["color"], p.tone), vz.ramp(look["color"], 0.0), 1.4 if p.outline else 0,
                              label if i == 0 else f"{label} – shade {i + 1}", **({} if look["opacity"] >= 0.85 else {"opacity": round(max(0.3, look["opacity"]), 2)}))
            first = first or made
        size = float(np.ptp(np.concatenate(picture.pieces[0].loops), axis=0).sum())
        if size > widest:
            best, widest = first, size
    return best


def _blob(x: float, y: float, r: float, power: float = 2.9) -> str:
    """둥근 네모(초타원)."""
    t = np.linspace(0, 2 * np.pi, 73)[:-1]
    c, s = np.cos(t), np.sin(t)
    pts = np.column_stack([np.sign(c) * np.abs(c) ** (2 / power), np.sign(s) * np.abs(s) ** (2 / power)])
    return vz.path_d([pts], x, y, r)


def particle(sheet: Sheet, look: Look, structure: dict, hand: str, x: float, y: float, r: float, name: str) -> str:
    """입자 하나(모양 · 물질)."""
    color = metal_color(look.metal)
    if look.shape == "subject":
        return sheet.pieces(subject(structure, hand, look.view), x, y, r, color, name)
    if look.shape == "cluster":
        first = ""
        for k, (dx, dy) in enumerate([(0, 0), (-0.62, -0.3), (0.55, -0.48), (-0.35, 0.58), (0.62, 0.35), (0.05, -0.85), (-0.9, 0.3)]):
            first = sheet.pieces(vz.sphere(3), x + dx * r, y + dy * r, r * 0.17, color, name if k == 0 else "") if k else \
                sheet.pieces(vz.sphere(3), x, y, r * 0.17, color, name)
        return first
    if look.shape == "sphere":
        return sheet.pieces(vz.sphere(), x, y, r * 0.5, color, name)
    if look.shape == "rod":
        return sheet.pieces([vz.Piece([np.column_stack([0.9 * np.sign(np.cos(t)) * 0.6 + 0.35 * np.cos(t), 0.35 * np.sin(t)])
                                       for t in [np.linspace(0, 2 * np.pi, 49)[:-1]]], 0.5, True)], x, y, r, color, name)
    return sheet.pieces(vz.crystal(look.shape, *(look.view or ())), x, y, r * 0.8, color, name)


def _outline(state: Look) -> np.ndarray:
    """볼록한 모양(결정 · 구)의 바깥 윤곽: 보이는 면들을 모두 감싸는 선."""
    from scipy.spatial import ConvexHull

    pieces = vz.crystal(state.shape, *(state.view or ())) if state.shape in vz.CRYSTALS else vz.sphere()
    points = np.concatenate([loop for p in pieces for loop in p.loops])
    return points[ConvexHull(points).vertices]


def _beaker(sheet: Sheet, x: float, y: float, r: float) -> str:
    w, h = r * 0.72, r * 0.92
    first = sheet.path(f"M{x - w:.1f} {y - h:.1f} L{x - w:.1f} {y + h * 0.82:.1f} C{x - w:.1f} {y + h:.1f} {x - w:.1f} {y + h:.1f} {x - w * 0.8:.1f} {y + h:.1f} "
                       f"L{x + w * 0.8:.1f} {y + h:.1f} C{x + w:.1f} {y + h:.1f} {x + w:.1f} {y + h:.1f} {x + w:.1f} {y + h * 0.82:.1f} L{x + w:.1f} {y - h:.1f} Z",
                       "#ffffff", GLASS_EDGE, 3, "Beaker")
    sheet.path(f"M{x - w + 5:.1f} {y - h * 0.2:.1f} L{x + w - 5:.1f} {y - h * 0.2:.1f} L{x + w - 5:.1f} {y + h * 0.8:.1f} L{x + w * 0.8:.1f} {y + h - 5:.1f} "
               f"L{x - w * 0.8:.1f} {y + h - 5:.1f} L{x - w + 5:.1f} {y + h * 0.8:.1f} Z", LIQUID, name="Solution")
    sheet.add("line", "Rim", x1=x - w * 1.14, y1=y - h, x2=x + w * 1.14, y2=y - h, color=GLASS_EDGE, width=4)
    for k in range(3):
        sheet.add("line", "", x1=x + w * 0.45, y1=y + h * (0.02 + 0.26 * k), x2=x + w * 0.82, y2=y + h * (0.02 + 0.26 * k), color=GLASS_EDGE, width=2)
    return first


def _tube(sheet: Sheet, look: Look, structure: dict, hand: str, x: float, y: float, r: float, name: str) -> str:
    """원심관: 바닥에 가라앉은 입자."""
    w, top, neck, tip = r * 0.46, y - r, y + r * 0.35, y + r
    outline = f"M{x - w:.1f} {top:.1f} L{x - w:.1f} {neck:.1f} L{x - w * 0.22:.1f} {tip:.1f} L{x + w * 0.22:.1f} {tip:.1f} L{x + w:.1f} {neck:.1f} L{x + w:.1f} {top:.1f} Z"
    first = sheet.path(outline, "#ffffff", GLASS_EDGE, 3, "Centrifuge tube")
    level = y - r * 0.45
    sheet.path(f"M{x - w + 4:.1f} {level:.1f} L{x + w - 4:.1f} {level:.1f} L{x + w - 4:.1f} {neck:.1f} L{x + w * 0.2:.1f} {tip - 5:.1f} L{x - w * 0.2:.1f} {tip - 5:.1f} "
               f"L{x - w + 4:.1f} {neck:.1f} Z", LIQUID, name="Liquid")
    sheet.add("rect", "Cap", x=x - w * 1.12, y=top - r * 0.2, w=w * 2.24, h=r * 0.2, color=GLASS_EDGE, width=2, fill="#b9cbd9")
    small = Look(shape=look.shape if look.shape != "cluster" else "sphere", metal=look.metal)
    for dx, dy in ((-0.42, 0.18), (0.42, 0.18), (0.0, 0.46)):
        particle(sheet, small, structure, hand, x + dx * w, y + dy * r, r * (0.17 if small.shape == "subject" else 0.21), name)
    return first


def look(sheet: Sheet, state: Look, structure: dict, hand: str, x: float, y: float, r: float, name: str) -> str:
    """단계의 모습 전체. 돌려주는 값은 바깥 윤곽 레이어(화살표가 붙는 곳)."""
    if state.parts:
        built = built_of(structure, state.parts)
        center, half = vz.frame_of(built, *(state.view or ()))
        whole = vz.frame_of(built_of(structure, tuple(p["id"] for p in structure["parts"])), *(state.view or ()))[1]
        return assembly(sheet, built, x, y, r, (center, max(half, min(whole, half / 0.45))), name, state.view)
    if state.apparatus not in ("", "beaker", "tube"):
        return apparatus.draw(sheet, state.apparatus, x, y, r)
    if state.tube:
        return _tube(sheet, state, structure, hand, x, y + r * 0.1, r * 0.9, name)
    if state.shape is None:
        return _beaker(sheet, x, y, r)
    if not state.shell:
        return particle(sheet, state, structure, hand, x, y, r, name)
    first = sheet.path(_blob(x, y, r * 1.12), GLASS, GLASS_EDGE, 2.5, "Shell")
    if state.porous:
        for k in range(22):
            a = 2 * np.pi * k / 22
            c, s = np.cos(a), np.sin(a)
            rr = r * (0.98 if k % 2 else 0.9) / max(abs(c), abs(s)) ** 0.42
            sheet.add("ellipse", "Pore", x=x + rr * c - r * 0.045, y=y + rr * s - r * 0.045, w=r * 0.09, h=r * 0.09, color=GLASS_EDGE, width=1, fill="#ffffff")
    if state.cavity:  # 빈 속: 주인공 모양의 윤곽만
        hole = subject(structure, hand, state.view)[0].loops if state.shape == "subject" else [_outline(state)]
        sheet.path(vz.path_d(hole, x, y, r * 0.72), "#f7fafc", GLASS_EDGE, 2, "Cavity")
        if state.seed:
            sheet.pieces(vz.sphere(), x, y, r * 0.19, metal_color(state.metal), f"{state.metal} seed")
    else:
        particle(sheet, state, structure, hand, x, y, r * 0.72, name)
    return first


def art(sheet: Sheet, structure: dict, a: dict) -> str:
    """장면 속 그림 하나(schemas.SceneArt 의 값). 처음 그릴 때와 장면만 다시 그릴 때 같은 길을 쓴다."""
    view = None if a.get("yaw") is None and a.get("pitch") is None else (float(a.get("yaw") or 0), float(a.get("pitch") or 0))
    state = Look(shape=a.get("shape"), metal=a.get("metal") or structure.get("material") or "Au", shell=a.get("shell", False), porous=a.get("porous", False),
                 cavity=a.get("cavity", False), seed=a.get("seed", False), tube=a.get("vessel") == "tube", parts=tuple(a.get("parts") or ()),
                 apparatus=a.get("vessel") or "", view=view)
    hand, values, name = a.get("hand", "right"), a.get("values") or {}, a.get("name", "")
    x, y, r = a["x"], a["y"], a["r"]
    sheet.group = a["group"]
    try:
        if structure["model"] != "composed":
            return look(sheet, state, {**structure, **values}, hand, x, y, r, name)
        if not state.parts:
            return look(sheet, state, structure, hand, x, y, r, name)
        if not (a.get("alone") or a.get("half")):  # 단계: 전체 크기를 보고 축척을 정한다
            from app.composed.schema import Composed
            from app.composed.variants import changed

            return look(sheet, state, changed(Composed.model_validate(structure), hand, values=values, material=a.get("metal"), among=state.parts), hand, x, y, r, name)
        built = built_of(structure, state.parts, hand, values, a.get("metal"), fine=88 if a.get("alone") else 56)
        frame = (vz.frame_of(built, *(view or ()))[0], a["half"]) if a.get("half") else None
        return assembly(sheet, built, x, y, r, frame, name, view)
    finally:
        sheet.group = None
