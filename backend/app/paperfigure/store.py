"""논문 읽기 하나 → 그림(레이어)과 미리 보기. 구조를 만드는 데 몇 초 걸려 한 번 그린 것은 보관함 옆에 남긴다."""

from __future__ import annotations

import json
import threading
from pathlib import Path

from app.papers import library

VERSION = 2  # 그리는 방법이 바뀌면 올린다(예전 것은 다시 그림)
PREVIEW_WIDTH = 1000
_one = threading.Lock()


class NothingToDraw(Exception):
    """단계도 값도 줄거리도 없는 읽기."""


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
