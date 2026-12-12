"""논문 읽기에서 AI 가 적은 구조(값 + 부품) → Composed. 부품마다 따로 검사해서, 틀린 부품만 빼고 나머지는 살린다.

모양 칸은 JSON 글(shape_json)로 받는다: 부품 말은 칸이 많고 겹겹이라 응답 스키마로 다 적으면 너무 커지고, 한 부품이 틀려도 전체를 잃는다.
"""

from __future__ import annotations

import json
import math

from pydantic import ValidationError

from app.composed import expr
from app.composed.build import build
from app.composed.schema import DIMS, REPEAT_DIMS, Composed, Part, Value

BASES = ("stated_in_text", "measured_from_figure", "assumed")

PROMPT = """- "structure": the 3D structure this paper is about, ASSEMBLED FROM PARTS that you describe yourself. Do not force it into a known
  template: describe what THIS paper made or studied - a particle, a device stack, a porous material, a scaffold, a chip, an instrument part,
  a cell or a molecule assembly. Any field of science. Parts may also be things that exist only during some steps (templates, seeds, masks, substrates).
  values: every number the shape needs, as named values {name: lower_snake_case, label, value, unit: nm|deg|count|ratio, basis, page, quote}.
    Convert lengths to nm (1 um = 1000 nm, 1 mm = 1000000 nm). basis "stated_in_text" needs a verbatim quote that contains the number; "measured_from_figure"
    needs the caption quote; use "assumed" (empty quote, page 0) for numbers you chose because the paper does not give them. Never present an assumed number as stated.
  parts: in drawing order, each {id, label, material: as named in the paper ("" if unknown), color: "" or "#rrggbb" only if the paper or a
    strong convention gives it, finish: auto|metal|glass|glossy|matte, opacity 0-1, shape_json, page, quote: sentence that describes this part or ""}.
    shape_json is JSON text: {"solid": SOLID} or {"coat": {"of": "earlier_part_id", "thickness": E}}, plus optional
    "join": [SOLID...] (add), "cuts": [SOLID...] (remove), "within": [SOLID...] (keep only inside), "hollow": E (wall thickness, inside removed),
    "repeats": [REPEAT...] (copies of the finished part).
    E = a number or an expression using value names, + - * / ^ ( ), sqrt sin cos tan (degrees) min max abs pi. Always use value names, not copied numbers.
    Coordinates: right-handed, nm, +Y is up, the long axis of a solid is +Y, solids are centred on their position.
    SOLID = {"kind", "dims": {...}, "position": [E,E,E], "axis": [E,E,E] (direction +Y turns to), "spin": E (degrees about that axis), "repeats": [REPEAT...]}
    kinds and dims: sphere{radius} ellipsoid{x,y,z full widths} box{x,y,z,round?} cylinder{radius,height,round?} cone{bottom,top radii,height}
      capsule{radius,length end to end} prism{sides,radius,height,round?} torus{radius,tube}
      polyhedron{round?} with "facets":[{"h","k","l","distance": centre to face,"family":true}] for crystals (cube = {100}, octahedron = {111}, several families = truncated shapes)
      extrude{height} with "points":[[x,z]...] closed outline, or extrude{height,width} with "points" = centre line of a curved wall, channel or groove; revolve{} with "points":[[radius,y]...] outline turned about Y
      tube{radius} with "points":[[x,y,z]...], or "path":[x(t),y(t),z(t)] t=0..1, or dims turns,coil_radius,pitch for a right-handed helix
      network{cell,wall} with "variant" gyroid|diamond|primitive (needs "within"); implicit{x,y,z region} with "formula" f(x,y,z) < 0 inside
    REPEAT = {"kind","dims"}: grid{nx,ny,nz,dx,dy,dz} hex{nx,nz,spacing} ring{count,radius,turn?,start?} helix{count,radius,pitch,turns} stack{count,step,twist?}
      on_sphere{count,radius} (+Y points outward) scatter{count,x,y,z,gap?} symmetry with "group" cubic|tetrahedral|twofold|threefold|fourfold|sixfold
    Build unusual shapes instead of simplifying them away. Useful patterns:
      - carve a feature once and copy it by symmetry: a cube with a swirling groove on every face = box with "cuts":[one extrude with width along a curved centre line, positioned at y = edge/2,
        starting next to the face centre and bending past one edge, "repeats":[{"kind":"symmetry","group":"cubic"}]]. cubic makes 24 copies (4 per face) and only rotates, so an off-centre feature makes the solid chiral.
      - growth stages are separate parts in the same place (seed, intermediate crystal, final particle), shown one at a time with step "parts".
      - a mould or void: hollow the mould, or give it "cuts" equal to the solids of the shape that was inside it.
    Keep at most 25 parts and 2000 copies; draw a representative piece of large arrays. Cut a window (cuts) when the inside matters.
  handedness: "right" unless the paper says the structure is left-handed (then write the right-handed shape and set "left"; it is mirrored).
  final_parts: ids of the parts present in the finished structure.
"""

STEP_PROMPT = """  Each step also has "parts": ids of the structure parts that are present when the step is finished (so the state of the object can be drawn;
  empty when nothing of it exists yet or the step is a measurement), and "apparatus": the vessel or instrument where the step happens:
  beaker | tube (centrifuge tube, vial) | furnace | chamber (vacuum, glove box, incubator) | spin_coater | light (exposure, lasers) | microscope | chip | none.
"""

APPARATUS = ("none", "beaker", "tube", "furnace", "chamber", "spin_coater", "light", "microscope", "chip")


def _obj(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


_TEXT, _NUMBER, _WHOLE = {"type": "string"}, {"type": "number"}, {"type": "integer"}
SCHEMA = _obj({
    "name": _TEXT,
    "handedness": {"type": "string", "enum": ["right", "left"]},
    "values": {"type": "array", "items": _obj({
        "name": _TEXT, "label": _TEXT, "value": _NUMBER, "unit": {"type": "string", "enum": ["nm", "deg", "count", "ratio"]},
        "basis": {"type": "string", "enum": list(BASES)}, "page": _WHOLE, "quote": _TEXT})},
    "parts": {"type": "array", "items": _obj({
        "id": _TEXT, "label": _TEXT, "material": _TEXT, "color": _TEXT,
        "finish": {"type": "string", "enum": ["auto", "metal", "glass", "glossy", "matte"]}, "opacity": _NUMBER,
        "shape_json": _TEXT, "page": _WHOLE, "quote": _TEXT})},
    "final_parts": {"type": "array", "items": _TEXT},
})


def _slug(text: str) -> str:
    out = "".join(c if c.isascii() and c.isalnum() else "_" for c in str(text).lower()).strip("_")[:40]
    return out if out[:1].isalpha() else f"p_{out}"[:40]


def _problem(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        first = exc.errors()[0]
        return f"{'.'.join(str(p) for p in first.get('loc', ()))}: {first.get('msg', '')}"[:200]
    return str(exc)[:200]


def _value(raw: dict) -> Value:
    page = raw.get("page") or 0
    basis = raw.get("basis") if raw.get("basis") in BASES else "assumed"
    return Value(name=_slug(raw.get("name")), label=str(raw.get("label") or raw.get("name") or "")[:120], value=float(raw["value"]),
                 unit=raw.get("unit") if raw.get("unit") in ("nm", "deg", "count", "ratio") else "nm", basis=basis,
                 page=page if basis != "assumed" and page > 0 else None, quote=str(raw.get("quote") or "")[:600] if basis != "assumed" else "")


_REMARKS = {"label", "name", "id", "note", "notes", "comment", "description"}


def _tidy(item, table: dict = DIMS):
    """AI 가 칸 자리를 틀린 것만 바로잡는다: 치수를 dims 밖에 적었으면 안으로, 설명 칸은 뺀다. 모양이 달라질 수 있는 다른 모르는 칸은 두어 검사에서 걸리게 한다."""
    if not isinstance(item, dict) or item.get("kind") not in table:
        return item
    need, extra = table[item["kind"]]
    out = {k: v for k, v in item.items() if v is not None and k not in _REMARKS}
    stray = {k: out.pop(k) for k in (*need, *extra) if k in out}
    if stray:
        out["dims"] = {**stray, **(out.get("dims") or {})}
    if isinstance(out.get("repeats"), list):
        out["repeats"] = [_tidy(r, REPEAT_DIMS) for r in out["repeats"]]
    return out


def _part(raw: dict) -> Part:
    shape = json.loads(raw.get("shape_json") or "{}")
    if not isinstance(shape, dict):
        raise ValueError("shape_json is not an object")
    for key in ("solid", "join", "cuts", "within", "repeats"):
        table = REPEAT_DIMS if key == "repeats" else DIMS
        if isinstance(shape.get(key), list):
            shape[key] = [_tidy(s, table) for s in shape[key]]
        elif key != "repeats":
            shape[key] = _tidy(shape.get(key), table)
    color, finish, page = raw.get("color") or None, raw.get("finish"), raw.get("page") or 0
    opacity = float(raw.get("opacity") or 1)
    return Part.model_validate({
        **{k: v for k, v in shape.items() if k in ("solid", "coat", "join", "cuts", "within", "hollow", "repeats") and v not in (None, [])},
        "id": _slug(raw.get("id")), "label": str(raw.get("label") or "")[:120], "material": str(raw.get("material") or "")[:60],
        "color": color if color and len(color) == 7 and color.startswith("#") else None,
        "finish": finish if finish in ("metal", "glass", "glossy", "matte") else None, "opacity": min(max(opacity, 0.05), 1.0),
        "page": page if page > 0 else None, "quote": str(raw.get("quote") or "")[:600]})


def to_composed(raw: dict | None) -> tuple[Composed | None, list[dict]]:
    """(구조, 알림). 값 · 부품마다 검사하고, 식이 모르는 이름을 쓰거나 만들 수 없는 부품은 뺀다. 그릴 부품이 없으면 None."""
    if not raw or not raw.get("parts"):
        return None, [{"code": "structure_missing", "name": "", "problem": ""}]
    notes: list[dict] = []
    values: dict[str, Value] = {}
    for item in raw.get("values") or []:
        try:
            value = _value(item)
            if not math.isfinite(value.value):
                raise ValueError("not a finite number")
            if value.name in {"x", "y", "z", "t", *expr.CONSTANTS, *expr.FUNCTIONS}:
                raise ValueError("reserved name")
            values.setdefault(value.name, value)
        except (ValidationError, ValueError, TypeError, KeyError) as exc:
            notes.append({"code": "structure_value_dropped", "name": str(item.get("name"))[:60], "problem": _problem(exc)})
    parts: list[Part] = []
    kept = list(values.values())[:80]
    for item in (raw.get("parts") or [])[:40]:
        name = str(item.get("label") or item.get("id"))[:80]
        try:
            part = _part(item)
            if any(p.id == part.id for p in parts):
                raise ValueError("duplicate part id")
            trial = Composed(values=kept, parts=[*parts, part], show=[part.id], resolution=40)
            failed = next((i for i in build(trial).issues if i["level"] == "error"), None)
            if failed:
                raise ValueError(f"{failed['params'].get('reason')}: {failed['params'].get('detail')}")
            parts.append(part)
        except (ValidationError, ValueError, TypeError, KeyError) as exc:
            notes.append({"code": "structure_part_dropped", "name": name, "problem": _problem(exc)})
    if not parts:
        return None, notes or [{"code": "structure_missing", "name": "", "problem": ""}]
    ids = [p.id for p in parts]
    final = [i for i in dict.fromkeys(_slug(i) for i in raw.get("final_parts") or []) if i in ids]
    return Composed(name=str(raw.get("name") or "")[:160], handedness="left" if raw.get("handedness") == "left" else "right",
                    values=kept, parts=parts, show=final if final and len(final) < len(ids) else None), notes


def step_parts(steps: list[dict], composed: Composed | None) -> None:
    """단계에 적힌 부품 이름을 구조에 있는 것만 남긴다(제자리에서 고침)."""
    ids = {p.id for p in composed.parts} if composed else set()
    for step in steps:
        step["parts"] = [i for i in dict.fromkeys(_slug(i) for i in step.get("parts") or []) if i in ids]
        if step.get("apparatus") not in APPARATUS:
            step["apparatus"] = "none"


def check_quotes(composed: Composed | None, pages: list[str]) -> None:
    """값 · 부품의 인용을 논문 원문과 대조해 verified 를 적는다."""
    from app.papers import quotes

    for item in [*composed.values, *composed.parts] if composed else []:
        if item.quote:
            found = quotes.find_quote(item.quote, pages, item.page)
            item.verified = found is not None
            item.page = found or item.page
