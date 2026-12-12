"""부품 조립 구조 → 화면 · 렌더 · 그림이 같이 쓰는 결과(Built). 부품마다 색 · 물질 · 마감 · 이름을 따로 가진다."""

from __future__ import annotations

from app.chiral import builders
from app.composed import expr, repeat
from app.composed.looks import look_of
from app.composed.mesh import Maker
from app.composed.schema import Composed


def reason(exc: Exception) -> dict:
    """만들지 못한 이유: 화면이 번역할 코드와 자세한 글(칸 이름 = 식)."""
    if isinstance(exc, repeat.TooMany):
        return {"reason": "too_many_copies", "detail": str(exc.count)}
    if isinstance(exc, expr.ExprError):
        return {"reason": exc.reason, "detail": " = ".join(dict.fromkeys(t for t in (exc.name, exc.text) if t))[:120]}
    return {"reason": "cannot_build", "detail": str(exc)[:120]}


def build(composed: Composed) -> builders.Built:
    built = builders.Built(method=(
        "assembled from the parts listed below: plain solids are meshed directly and copied to every repeat position; "
        "parts with joins, cuts, a hollow inside or a coating are combined as signed distance fields on a cubic grid "
        "(VTK flying edges + Taubin smoothing). Lengths are the expressions written in each part."
    ))
    maker = Maker(composed)
    shown = set(composed.show) if composed.show is not None else None
    for i, part in enumerate(composed.parts):
        if shown is not None and part.id not in shown:
            continue
        name = part.label or part.id
        try:
            made = maker.part(part)
        except (expr.ExprError, repeat.TooMany, ValueError, MemoryError) as exc:
            maker.issue("error", "composed_part_failed", part=name, **reason(exc))
            continue
        role = f"part:{part.id}"
        built.looks[role] = look_of(part, i)
        built.add(role, (made.verts, made.faces))
        built.derived.append({"name": "part_volume", "label": name, "value": float(f"{made.volume:.6g}"), "unit": "nm³"})
        if made.copies > 1:
            built.derived.append({"name": "part_copies", "label": name, "value": made.copies, "unit": None})
    for issue in maker.issues:
        built.issue(issue["level"], issue["code"], **issue["params"])
    box = built.bounds()
    if box:
        for axis, (lo, hi) in zip("xyz", ((box[0], box[1]), (box[2], box[3]), (box[4], box[5]))):
            built.value(f"size_{axis}", float(f"{hi - lo:.6g}"), "nm")
    return built
