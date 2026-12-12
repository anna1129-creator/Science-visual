"""말로 고치기(edit_by_words): AI 가 돌려준 '바꿀 값 목록'(JSON 경로 + 값)을 사양에 적용하고, 원래 검사(pydantic)로 확인한다.

- AI 는 값만 낸다. 코드도, 픽셀도 만들지 않는다. 적용은 여기서 하나씩, 고칠 수 있는 곳(ALLOWED)만.
- 한 줄씩 적용 → 검사. 검사에 걸리면 그 줄만 되돌리고 이유를 남긴다(나머지는 살림).
- 결과는 '제안'이다. 화면이 미리 보여 주고 사용자가 [적용]해야 바뀐다(실행 취소 가능).
"""

from __future__ import annotations

import copy
import json
import secrets

from pydantic import ValidationError

from app.charts.schema import ChartSpec
from app.imageedit.schemas import ImageEditSpec
from app.projects.scene import Scene

TARGETS = ("image", "scene", "chart")
MODELS = {"image": ImageEditSpec, "scene": Scene, "chart": ChartSpec}
MAX_OPS = 60

# 고칠 수 있는 곳(경로의 첫 칸). 그림: 편집 기록 · 축척 · 그림 종류는 사람만(데이터 · 잠금에 닿음).
ALLOWED = {"image": ("layers", "adjust", "dpi"), "scene": ("objects", "view", "camera", "section", "animation"),
           "chart": ("kind", "x", "series", "x_range", "y_range", "log_x", "log_y", "texts", "style", "stats", "animate")}
# 장면: 데이터 연결 · 분석 · 출처 · 측정 구조 값은 AI 가 바꾸지 않는다.
# 그래프: 어느 표를 쓰는지 · 행 거르기는 데이터를 바꾸는 일이라 사람만.
DENIED_PARTS = {"image": set(), "scene": {"data", "analysis", "sources", "chiral", "source_node", "dataset_id"},
                "chart": {"table_id", "filters"}}

GUIDE = {
    "image": (
        "Target: a figure image edit document. Coordinates are image pixels, origin top-left, x right, y down. "
        "layers is drawn in order (later = on top). Layer kinds: text {x,y = top-left, text, size = text height px, color, bold, italic, "
        "font sans|arial|serif, background color|null}; line/arrow {x1,y1,x2,y2, color, width, head (arrow-head length px; 0 for line), "
        "dash, both}; rect/ellipse {x,y,w,h, color, width (0 = no outline), fill color|null}; scale_bar {x,y = bottom-left, length in "
        "calibration unit, thickness, color, label_size, show_label} (only when calibration exists; never invent calibration); inset "
        "{sx,sy,sw,sh = source box, x,y,w = where it is drawn, color, width, show_source}. image {src,x,y,w,h,rotation} is a picture taken from a paper: move or resize it, never create one or change src. Every layer also has id, name, visible, locked, "
        "opacity 0-1. adjust applies to the whole image: black 0-254, white 1-255, brightness -100..100, contrast -100..100, gamma "
        "0.2-5, saturation -100..100, grayscale, invert, tint none|green|magenta|red|blue|cyan|yellow. You may only change /layers, "
        "/adjust and /dpi. New layers need a kind and their required fields; ids of new layers may be omitted."
    ),
    "scene": (
        "Target: a 3D scene used to render a scientific video. Units are scene units; colors are #rrggbb. objects[] have id "
        "(letters, digits, _ or -), name, type, visible, transform {position, rotation (degrees), scale}, opacity, wireframe, material "
        "{base_color, roughness 0-1, metalness 0-1}. New objects use type geometry with shape {kind box|sphere|plane|helix|tube, size "
        "[x, y, z], helix {handedness right|left, turns, radius, pitch, tube_radius} for helix, tube {points [[x, y, z], ...], radius, "
        "smooth, closed} for tube}; the helix axis is the object's +Y. view {background, grid, axes, look scientific|studio|bright|cinematic}. camera {position, target, fov}. "
        "animation {duration s, fps, interpolation, camera[] keys {time, position, target, fov}, tracks[] per object {object_id, "
        "transform[] keys {time, position, rotation, scale, opacity, visible}, spin {axis 0|1|2, deg_per_s, start, end}}, captions[] "
        "{start, end, title, subtitle, place, visible}, captions_on, effects {scale_bar, fade_cuts, fade_seconds, dust, light_sweep, "
        "sweep_degrees, floor}, cuts[], shots[] {id, title, subtitle, duration, move, target, caption, zoom}}. You may only change "
        "/objects, /view, /camera, /section and /animation. Never change data bindings, analyses, measured structure values or "
        "their sources; never add dataset or analysis objects."
    ),
    "chart": (
        "Target: one 2D chart drawn from a data table. kind line|scatter|bar|histogram|box. x = column key for the x axis. "
        "series[] {y = column key, label, color #rrggbb, error = column key used as +/- error bars or null, visible}. x_range, "
        "y_range = [min, max] or null (auto). log_x, log_y booleans. texts {title, title_on, x_label, y_label (empty = column name), "
        "axis_labels_on, legend_on, legend_position upper right|upper left|lower right|lower left|outside, caption, caption_on}. "
        "style {theme light|dark, font_size 6-40, grid, line_width, marker_size, bins 2-500 for histograms}. stats {mean_line, "
        "fit none|linear}. animate {enabled, seconds}. Use only column keys listed in context.columns. You may not change "
        "table_id or filters (they change which data is shown)."
    ),
}


def _tokens(path: str) -> list[str]:
    if not path.startswith("/"):
        raise ValueError("path must start with /")
    return [p.replace("~1", "/").replace("~0", "~") for p in path[1:].split("/")]


def _parent(doc, tokens: list[str]):
    node = doc
    for t in tokens[:-1]:
        node = node[int(t)] if isinstance(node, list) else node[t]
    return node, tokens[-1]


def _apply_one(doc, op: str, tokens: list[str], value) -> None:
    parent, last = _parent(doc, tokens)
    if isinstance(parent, list):
        if op == "add":
            index = len(parent) if last == "-" else int(last)
            if not 0 <= index <= len(parent):
                raise IndexError(last)
            parent.insert(index, value)
        elif op == "replace":
            parent[int(last)] = value
        else:
            del parent[int(last)]
    elif isinstance(parent, dict):
        if op == "replace" and last not in parent:
            raise KeyError(last)
        if op == "remove":
            del parent[last]
        else:
            parent[last] = value
    else:
        raise TypeError("not a container")


def _validate(target: str, doc: dict) -> dict:
    return MODELS[target].model_validate(doc).model_dump(mode="json")


def _check_columns(target: str, doc: dict, columns: set[str] | None) -> None:
    """그래프: 표에 없는 열을 가리키면 거절(그리면 빈 그래프가 됨)."""
    if target != "chart" or not columns:
        return
    used = [doc.get("x")] + [c for s in doc.get("series", []) for c in (s.get("y"), s.get("error"))]
    missing = sorted({c for c in used if c and c not in columns})
    if missing:
        raise ValueError(f"unknown column: {', '.join(missing)}"[:200])


def _fill_ids(target: str, doc: dict) -> None:
    """새 그림 레이어에 id 가 없거나 겹치면 새로 붙인다."""
    if target != "image":
        return
    seen: set[str] = set()
    for layer in doc.get("layers", []):
        if isinstance(layer, dict):
            if not layer.get("id") or layer["id"] in seen:
                layer["id"] = f"ai_{secrets.token_hex(4)}"
            seen.add(layer["id"])


def _short(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        first = exc.errors()[0]
        return f"{'.'.join(str(p) for p in first.get('loc', ()))}: {first.get('msg', '')}"[:200]
    return f"{type(exc).__name__}: {exc}"[:200]


def apply(target: str, doc: dict, patch: list[dict], context: dict | None = None) -> dict:
    """적용 결과: proposed(검사를 통과한 새 사양) · applied · rejected(이유)."""
    current = _validate(target, doc)
    raw = context.get("columns") if isinstance(context, dict) else None
    columns = {str(c) for c in raw} if isinstance(raw, list) else None
    applied: list[dict] = []
    rejected: list[dict] = []
    for item in patch[:MAX_OPS]:
        op, path = item.get("op"), str(item.get("path", ""))
        record = {"op": op, "path": path}
        try:
            if op not in ("add", "replace", "remove"):
                raise ValueError("unknown op")
            tokens = _tokens(path)
            if not tokens or tokens[0] not in ALLOWED[target]:
                raise PermissionError("not editable by AI")
            if DENIED_PARTS[target] & set(tokens):
                raise PermissionError("not editable by AI")
            value = None if op == "remove" else json.loads(item.get("value_json") or "null")
            if target == "scene" and tokens[0] == "objects" and isinstance(value, dict) and value.get("type") in ("dataset", "analysis"):
                raise PermissionError("not editable by AI")
            if DENIED_PARTS[target] and isinstance(value, (dict, list)) and DENIED_PARTS[target] & _keys(value):
                raise PermissionError("not editable by AI")
            trial = copy.deepcopy(current)
            _apply_one(trial, op, tokens, value)
            _fill_ids(target, trial)
            checked = _validate(target, trial)
            _check_columns(target, checked, columns)
            current = checked
            applied.append(record)
        except (ValueError, KeyError, IndexError, TypeError, PermissionError, ValidationError) as exc:
            rejected.append({**record, "reason": _short(exc)})
    for item in patch[MAX_OPS:]:
        rejected.append({"op": item.get("op"), "path": item.get("path"), "reason": "too many changes"})
    return {"proposed": current, "applied": applied, "rejected": rejected}


def _keys(value) -> set[str]:
    out: set[str] = set()
    if isinstance(value, dict):
        for k, v in value.items():
            out.add(k)
            out |= _keys(v)
    elif isinstance(value, list):
        for v in value:
            out |= _keys(v)
    return out


def compact_scene(scene: dict) -> dict:
    """AI 에 보낼 장면: 긴 배열(관 점 · 측정 구조 · 출처)은 줄여서(그 칸은 어차피 고칠 수 없음)."""
    out = copy.deepcopy(scene)
    out.pop("publication", None)
    out.pop("charts", None)
    for obj in out.get("objects", []):
        shape = obj.get("shape") or {}
        if (shape.get("tube") or {}).get("points"):
            shape["tube"]["points"] = f"<{len(shape['tube']['points'])} points, not editable>"
        if shape.get("chiral"):
            shape["chiral"] = "<measured structure, not editable>"
        shape.pop("sources", None)
    return out
