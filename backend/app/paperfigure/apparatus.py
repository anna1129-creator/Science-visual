"""단계가 일어나는 기구의 단순한 그림. 물체가 아직 없는 단계(준비 · 측정 · 처리)에 쓴다."""

from __future__ import annotations

EDGE, BODY, LIGHT, WARM, DARK = "#7f9fb8", "#dfe8ef", "#f6f9fb", "#f0a35a", "#5d6f80"
NAMES = {"furnace": "Furnace", "chamber": "Chamber", "spin_coater": "Spin coater", "light": "Exposure", "microscope": "Microscope", "chip": "Chip"}


def _poly(points) -> str:
    return "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in points) + " Z"


def _ring(x: float, y: float, rx: float, ry: float) -> str:
    k = 0.5523
    return (f"M{x - rx:.1f} {y:.1f} C{x - rx:.1f} {y - k * ry:.1f} {x - k * rx:.1f} {y - ry:.1f} {x:.1f} {y - ry:.1f} "
            f"C{x + k * rx:.1f} {y - ry:.1f} {x + rx:.1f} {y - k * ry:.1f} {x + rx:.1f} {y:.1f} C{x + rx:.1f} {y + k * ry:.1f} {x + k * rx:.1f} {y + ry:.1f} {x:.1f} {y + ry:.1f} "
            f"C{x - k * rx:.1f} {y + ry:.1f} {x - rx:.1f} {y + k * ry:.1f} {x - rx:.1f} {y:.1f} Z")


def draw(sheet, kind: str, x: float, y: float, r: float) -> str:
    """기구 하나. 돌려주는 값은 바깥 윤곽 레이어."""
    s = r * 0.9
    box = lambda x0, y0, x1, y1: _poly([(x + x0 * s, y + y0 * s), (x + x1 * s, y + y0 * s), (x + x1 * s, y + y1 * s), (x + x0 * s, y + y1 * s)])  # noqa: E731
    name = NAMES.get(kind, "Step")
    if kind == "furnace":
        first = sheet.path(box(-1, -0.8, 1, 0.8), BODY, EDGE, 3, name)
        sheet.path(box(-0.72, -0.5, 0.72, 0.4), "#4a4f57", EDGE, 2, "Furnace chamber")
        for k in range(3):
            a = x + (-0.5 + 0.36 * k) * s
            sheet.path(f"M{a:.1f} {y + 0.28 * s:.1f} C{a + 0.22 * s:.1f} {y + 0.1 * s:.1f} {a - 0.08 * s:.1f} {y - 0.1 * s:.1f} {a + 0.14 * s:.1f} {y - 0.32 * s:.1f}", None, WARM, 5, "Heat")
        return first
    if kind == "chamber":
        first = sheet.path(_ring(x, y, s, s * 0.82), BODY, EDGE, 3, name)
        sheet.path(_ring(x, y, s * 0.66, s * 0.52), LIGHT, EDGE, 2, "Window")
        sheet.path(box(-0.42, 0.18, 0.42, 0.28), DARK, name="Stage")
        return first
    if kind == "spin_coater":
        first = sheet.path(box(-0.85, 0.35, 0.85, 0.85), BODY, EDGE, 3, name)
        sheet.path(box(-0.07, 0.02, 0.07, 0.35), DARK, name="Shaft")
        sheet.path(_ring(x, y, s * 0.8, s * 0.17), LIGHT, EDGE, 2.5, "Substrate")
        sheet.path(f"M{x:.1f} {y - 0.75 * s:.1f} C{x + 0.16 * s:.1f} {y - 0.5 * s:.1f} {x + 0.14 * s:.1f} {y - 0.36 * s:.1f} {x:.1f} {y - 0.36 * s:.1f} "
                   f"C{x - 0.14 * s:.1f} {y - 0.36 * s:.1f} {x - 0.16 * s:.1f} {y - 0.5 * s:.1f} {x:.1f} {y - 0.75 * s:.1f} Z", "#9cc4e4", EDGE, 1.5, "Drop")
        return first
    if kind == "light":
        first = sheet.path(box(-0.9, 0.5, 0.9, 0.75), BODY, EDGE, 3, "Sample")
        sheet.path(_poly([(x - 0.3 * s, y - 0.85 * s), (x + 0.3 * s, y - 0.85 * s), (x + 0.42 * s, y - 0.55 * s), (x - 0.42 * s, y - 0.55 * s)]), DARK, name="Light source")
        sheet.path(_poly([(x - 0.4 * s, y - 0.52 * s), (x + 0.4 * s, y - 0.52 * s), (x + 0.72 * s, y + 0.48 * s), (x - 0.72 * s, y + 0.48 * s)]), "#ffe08a", name="Beam", opacity=0.6)
        return first
    if kind == "microscope":
        first = sheet.path(box(-0.75, 0.66, 0.75, 0.86), DARK, EDGE, 2, "Microscope base")
        sheet.path(f"M{x + 0.1 * s:.1f} {y - 0.62 * s:.1f} C{x + 0.75 * s:.1f} {y - 0.45 * s:.1f} {x + 0.75 * s:.1f} {y + 0.4 * s:.1f} {x + 0.3 * s:.1f} {y + 0.68 * s:.1f}", None, EDGE, 13, "Arm")
        sheet.path(box(-0.55, 0.3, 0.35, 0.4), DARK, name="Stage")
        sheet.path(_poly([(x - 0.24 * s, y - 0.85 * s), (x + 0.06 * s, y - 0.85 * s), (x + 0.06 * s, y - 0.02 * s), (x - 0.02 * s, y + 0.16 * s), (x - 0.16 * s, y + 0.16 * s), (x - 0.24 * s, y - 0.02 * s)]), BODY, EDGE, 2.5, "Objective")
        return first
    if kind == "chip":
        first = sheet.path(_poly([(x - s, y + 0.1 * s), (x - 0.2 * s, y - 0.45 * s), (x + s, y - 0.1 * s), (x + 0.2 * s, y + 0.5 * s)]), BODY, EDGE, 3, name)
        sheet.path(f"M{x - 0.6 * s:.1f} {y + 0.02 * s:.1f} L{x + 0.1 * s:.1f} {y + 0.1 * s:.1f} L{x + 0.62 * s:.1f} {y - 0.12 * s:.1f}", None, "#4c8fbf", 6, "Channel")
        return first
    # 정해진 기구가 없는 단계: 빈 시료대
    first = sheet.path(_ring(x, y + 0.25 * s, s * 0.85, s * 0.24), BODY, EDGE, 3, "Sample stage")
    sheet.path(_ring(x, y + 0.2 * s, s * 0.6, s * 0.15), LIGHT, EDGE, 1.5, "Sample")
    return first
