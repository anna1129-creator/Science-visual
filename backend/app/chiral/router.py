import asyncio
import base64

import numpy as np
from fastapi import APIRouter

from app.chiral import builders
from app.chiral import schemas as s
from app.chiral.presets import PRESETS
from app.composed.examples import EXAMPLES
from app.composed.schema import Composed
from app.types import Strict

router = APIRouter(prefix="/chiral", tags=["chiral"])
CATALOG_VERSION = 1


def _field(name: str, spec: dict) -> dict:
    """JSON 스키마 칸 하나 → 화면 입력 칸 설명(범위 · 단위 · 고를 값)."""
    out = {"name": name, "default": spec.get("default"), "unit": spec.get("unit")}
    if "enum" in spec:
        out.update(type="choice", choices=spec["enum"])
    elif spec.get("type") == "boolean":
        out["type"] = "boolean"
    else:
        out["type"] = "integer" if spec.get("type") == "integer" else "number"
        for key, target in (("minimum", "min"), ("maximum", "max"), ("exclusiveMinimum", "exclusive_min"), ("exclusiveMaximum", "exclusive_max")):
            if key in spec:
                out[target] = spec[key]
    return out


def model_catalog() -> list[dict]:
    """모양마다 칸 · 기본값 · 손잡이 칸 · 개념도 여부."""
    items = []
    for name, model in s.MODELS.items():
        props = model.model_json_schema()["properties"]
        hand = s.HAND_FIELD[name]
        items.append({
            "model": name,
            "hand_field": hand,
            "hand_values": list(s.HAND_VALUES[hand]),
            "conceptual": name in s.CONCEPTUAL,
            "approximate": name in s.APPROXIMATE,
            "fields": [_field(key, props[key]) for key in model.model_fields if key != "model" and not (name == "composed" and key != hand)],
            "defaults": model().model_dump(),
        })
    return items


@router.get("/catalog")
async def catalog():
    """모양 목록 · 칸 설명 · 견본(출처 인용 포함) · 역할 색."""
    return {"version": CATALOG_VERSION, "models": model_catalog(), "presets": PRESETS, "roles": builders.ROLES,
            "composed_examples": [{"id": key, "structure": Composed.model_validate(value).model_dump()} for key, value in EXAMPLES.items()]}


class BuildIn(Strict):
    structure: s.ChiralStructure


def _b64(array: np.ndarray, dtype) -> str:
    return base64.b64encode(np.ascontiguousarray(array, dtype=dtype).astype(np.dtype(dtype).newbyteorder("<")).tobytes()).decode("ascii")


def encode(built: builders.Built) -> dict:
    """결과 → JSON. 꼭짓점은 float32, 삼각형은 uint32(작은 끝 순서) base64."""
    parts = []
    for role, verts, faces in built.parts:
        parts.append({
            "role": role,
            **built.look(role),
            "vertices": int(len(verts)),
            "triangles": int(len(faces)),
            "positions": _b64(verts, np.float32),
            "indices": _b64(faces, np.uint32),
        })
    return {
        "unit": "nm",
        "parts": parts,
        "bounds": built.bounds(),
        "issues": built.issues,
        "derived": built.derived,
        "measured_handedness": built.measured_handedness,
        "method": built.method,
    }


@router.post("/build")
async def build_structure(body: BuildIn):
    """설정 → 모양(화면 · 렌더 · 계산이 같은 함수를 쓴다)."""
    built = await asyncio.to_thread(builders.build, body.structure)
    return encode(built)
