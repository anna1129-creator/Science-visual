"""조립 구조를 조금 바꾼 것(손잡이 · 금속 · 값 하나 · 보일 부품)과, 영상 동안 부품이 나타나고 사라지는 차례."""

from __future__ import annotations

from app.composed.looks import metal_of
from app.composed.schema import Composed


def changed(composed: Composed, handedness: str | None = None, *, material: str | None = None, values: dict[str, float] | None = None,
            among: tuple[str, ...] | list[str] | None = None, **_other) -> dict:
    """바꾼 구조(dict). material 은 금속 부품의 물질을 바꾼다. 금속이 여럿이면 지금 보이는 부품(among, 없으면 완성품) 가운데 마지막(바깥) 금속이 주인공이라
    그 금속만 바꾸고, 속의 씨앗 같은 다른 금속은 둔다."""
    out = composed.model_dump()
    if handedness:
        out["handedness"] = handedness
    if material:
        here = set(among or composed.show or ()) or {p.id for p in composed.parts}
        main = next((m for m in (metal_of(p.material) for p in reversed(composed.parts) if p.id in here) if m), None)
        for part in out["parts"]:
            if main and metal_of(part["material"]) == main:
                part.update(material=material, color=None)
    for item in out["values"]:
        if values and item["name"] in values and item["value"] != values[item["name"]]:
            item.update(value=values[item["name"]], basis="user", quote="", page=None, verified=None)
    return Composed.model_validate(out).model_dump()


PART_SHOTS = ("add_parts", "remove_parts", "show_parts")
CLEARING = ("grow_stages", "size_series", "compare_variants", "compare_materials", "compare_handedness", "vary")  # 화면을 비우고 따로 늘어놓는 장면


def walk(sb) -> tuple[set[str], list[tuple[set[str], set[str]]], set[str]]:
    """부품이 나타나고 사라지는 차례: (처음 있는 부품, 장면마다 (나타남, 사라짐), 끝에 있는 부품)."""
    composed = sb.subject.composed
    ids = {p.id for p in composed.parts}
    final = set(composed.show) if composed.show is not None else set(ids)
    first = next((s for s in sb.shots if s.kind in PART_SHOTS), None)
    if first is not None and first is sb.shots[0] and first.kind == "show_parts":
        here = set(first.parts) & ids  # 첫 장면부터 부품 상태를 정했으면 그 모습으로 시작
    else:
        here = set(final)
        seen: set[str] = set()
        for shot in sb.shots:
            if shot.kind == "show_parts":
                break
            if shot.kind in PART_SHOTS:
                for i in set(shot.parts) & ids - seen:
                    here.add(i) if shot.kind == "remove_parts" else here.discard(i)
                    seen.add(i)
    start, changes = set(here), []
    for shot in sb.shots:
        before, named = set(here), set(shot.parts) & ids
        if shot.kind == "add_parts":
            here |= named
        elif shot.kind == "remove_parts":
            here -= named
        elif shot.kind == "show_parts":
            here = named
        changes.append((here - before, before - here))
        if shot.kind in CLEARING:
            final = here or final
            here = set()
    return start, changes, here or final


def moving_parts(sb) -> set[str]:
    """영상 동안 나타나거나 사라지는 부품."""
    return {i for appear, vanish in walk(sb)[1] for i in appear | vanish}


def final_parts(sb) -> list[str]:
    """다 만든 모습의 부품(비교 장면 · 크기 기준). 논문이 완성품으로 적은 것이 먼저."""
    composed = sb.subject.composed
    if composed.show is not None:
        return list(composed.show)
    last = walk(sb)[2]
    return [p.id for p in composed.parts if p.id in last] or [composed.parts[0].id]


def present_parts(sb) -> list[str]:
    """영상 어느 때든 보이는 부품."""
    start, changes, last = walk(sb)
    keep = start | last | {i for appear, _ in changes for i in appear}
    return [p.id for p in sb.subject.composed.parts if p.id in keep]
