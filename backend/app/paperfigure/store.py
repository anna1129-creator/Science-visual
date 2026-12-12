"""논문 읽기 하나 → 그림(레이어)과 미리 보기. 구조를 만드는 데 몇 초 걸려 한 번 그린 것은 보관함 옆에 남긴다."""

from __future__ import annotations

import json
import re
import threading
from pathlib import Path

from app.papers import library

VERSION = 5  # 그리는 방법이 바뀌면 올린다(예전 것은 다시 그림)
PREVIEW_WIDTH = 1000
_one = threading.Lock()
_scene = threading.Lock()  # 장면 하나 다시 그리기는 미리 보기들을 기다리지 않는다


class NothingToDraw(Exception):
    """단계도 값도 줄거리도 없는 읽기."""


class CannotDraw(Exception):
    """이 값으로는 모양이 만들어지지 않음(너무 크거나 서로 맞지 않는 값)."""


def _path(storage_dir: Path, sha256: str, read_id: str, kind: str) -> Path:
    return library.folder(storage_dir, sha256) / "figures" / f"{read_id}_v{VERSION}.{kind}"


def white(width: int, height: int) -> bytes:
    from io import BytesIO

    from PIL import Image

    out = BytesIO()
    Image.new("RGB", (width, height), "#ffffff").save(out, "PNG")
    return out.getvalue()


def figure(storage_dir: Path, sha256: str, read_id: str) -> dict | None:
    """{title, layers, links, width, height}. 없는 읽기면 None."""
    read = library.get_read(storage_dir, sha256, read_id)
    if read is None:
        return None
    path = _path(storage_dir, sha256, read_id, "json")
    with _one:
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
        from app.paperfigure import compose, plan

        result = read.get("result") or {}
        if not (result.get("storyboard") or result.get("steps")):
            raise NothingToDraw
        made = plan.plan(result, "")
        out = {"title": made.title or "Figure", **compose.compose(made)}
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
        return out


def _plan(storage_dir: Path, sha256: str, read_id: str):
    read = library.get_read(storage_dir, sha256, read_id)
    if read is None:
        return None
    from app.paperfigure import plan

    result = read.get("result") or {}
    if not (result.get("storyboard") or result.get("steps")):
        raise NothingToDraw
    return plan.plan(result, "")


def choices(storage_dir: Path, sha256: str, read_id: str) -> dict | None:
    """장면 그림을 고칠 때 고를 수 있는 것: 모양 · 금속 · 기구, 조립 구조면 부품과 값."""
    made = _plan(storage_dir, sha256, read_id)
    if made is None:
        return None
    from app.composed.reader import APPARATUS
    from app.paperfigure import plan

    s = made.structure
    if s["model"] == "composed":
        from app.composed.looks import metal_of

        turned = re.search(r'"(?:twist|turns)": "?[^n"]|"kind": "helix"', json.dumps(s["parts"]))  # 감기거나 비틀린 부품
        return {"built_from_parts": True, "has_hand": bool(turned) or s["handedness"] == "left", "has_metal": any(metal_of(p["material"]) for p in s["parts"]), "parts": [{"id": p["id"], "label": p["label"] or p["id"]} for p in s["parts"]],
                "values": [{"name": v["name"], "label": v["label"] or v["name"], "unit": v["unit"], "value": v["value"]} for v in s["values"]],
                "shapes": [], "metals": list(plan.METALS), "vessels": [a for a in APPARATUS if a != "none"]}
    return {"built_from_parts": False, "has_hand": True, "has_metal": True, "parts": [], "shapes": ["subject", *(name for name, _ in plan.SHAPES)], "metals": list(plan.METALS), "vessels": ["beaker", "tube"],
            "values": [{"name": k, "label": plan.LABELS[k], "unit": "nm", "value": v} for k, v in s.items() if k in plan.LABELS and isinstance(v, (int, float))]}


def scene_art(storage_dir: Path, sha256: str, read_id: str, art: dict) -> dict | None:
    """장면 속 그림 하나를 바꾼 값으로 다시 그린다. 만들 수 없는 값이면 CannotDraw."""
    made = _plan(storage_dir, sha256, read_id)
    if made is None:
        return None
    from app.paperfigure import draw

    s = made.structure
    if s["model"] == "composed":
        known = {p["id"] for p in s["parts"]}
        art = {**art, "parts": [p for p in art["parts"] if p in known], "shape": None}
        if not art["parts"] and not art["vessel"]:
            raise CannotDraw
    sheet = draw.Sheet()
    with _scene:
        try:
            anchor = draw.art(sheet, s, art)
        except (ValueError, KeyError, StopIteration, IndexError) as exc:
            raise CannotDraw from exc
    if not sheet.layers or not anchor:
        raise CannotDraw
    return {"layers": sheet.layers, "anchor": anchor}


def preview(storage_dir: Path, sha256: str, read_id: str) -> bytes | None:
    """작은 미리 보기 PNG."""
    path = _path(storage_dir, sha256, read_id, "png")
    if path.is_file() and library.READ_ID.match(read_id):
        return path.read_bytes()
    drawn = figure(storage_dir, sha256, read_id)
    if drawn is None:
        return None
    from io import BytesIO

    from PIL import Image

    from app.imageedit import render
    from app.imageedit.schemas import ImageEditSpec

    spec = ImageEditSpec.model_validate({"content": "illustration", "layers": drawn["layers"], "links": drawn["links"]}).model_dump()
    base = path.with_suffix(".base.png")
    with _one:
        base.write_bytes(white(drawn["width"], drawn["height"]))
        try:
            full = Image.open(BytesIO(render.export(base, spec, "png"))).convert("RGB")
        finally:
            base.unlink(missing_ok=True)
        out = BytesIO()
        full.resize((PREVIEW_WIDTH, round(full.height * PREVIEW_WIDTH / full.width)), Image.LANCZOS).save(out, "PNG", optimize=True)
        path.write_bytes(out.getvalue())
    return out.getvalue()
