"""픽셀 계산(8비트 RGBA). 화면(frontend/src/features/imageedit/pixels.ts)과 같은 식을 쓴다 — 바꾸면 두 곳을 함께.

적용 순서: 편집 목록(ops) → 레벨 · 밝기 · 대비 · 감마(표 하나) → 채도 → 흑백 → 반전 → 단색.

레벨 · 밝기 · 대비 · 감마(입력 i 는 0~255):
    v  = clip((i - black) / (white - black), 0, 1)
    k  = (100 + contrast) / 100
    v1 = clip((v - 0.5) * k + 0.5 + brightness / 200, 0, 1)
    v2 = v1 ** (1 / gamma)
    출력 = floor(v2 * 255 + 0.5)
채도: l = 0.299 R + 0.587 G + 0.114 B(소수), c' = floor(clip(l + (c - l) × (1 + saturation / 100), 0, 255) + 0.5)
흑백: floor(0.299 R + 0.587 G + 0.114 B + 0.5)
반전: 255 - c
단색: l = floor(0.299 R + 0.587 G + 0.114 B + 0.5), c' = floor(l × 색 / 255 + 0.5)
알파는 바꾸지 않는다.
"""

import numpy as np


class OpError(ValueError):
    """편집이 그림 밖을 가리키는 등 적용할 수 없음."""

    def __init__(self, index: int, kind: str):
        super().__init__(f"op {index} ({kind}) is outside the image")
        self.index = index
        self.kind = kind


def tone_lut(brightness: float = 0, contrast: float = 0, gamma: float = 1.0, black: int = 0, white: int = 255) -> np.ndarray:
    """0~255 → 0~255 표(레벨 · 밝기 · 대비 · 감마)."""
    v = np.clip((np.arange(256, dtype=np.float64) - black) / (white - black), 0, 1)
    k = (100 + contrast) / 100
    v = np.clip((v - 0.5) * k + 0.5 + brightness / 200, 0, 1)
    v = v ** (1 / gamma)
    return np.floor(v * 255 + 0.5).astype(np.uint8)


def grayscale(rgba: np.ndarray) -> np.ndarray:
    r, g, b = (rgba[..., i].astype(np.float64) for i in range(3))
    y = np.floor(0.299 * r + 0.587 * g + 0.114 * b + 0.5).astype(np.uint8)
    out = rgba.copy()
    out[..., 0] = out[..., 1] = out[..., 2] = y
    return out


def _luma(rgba: np.ndarray) -> np.ndarray:
    return 0.299 * rgba[..., 0].astype(np.float64) + 0.587 * rgba[..., 1].astype(np.float64) + 0.114 * rgba[..., 2].astype(np.float64)


def saturate(rgba: np.ndarray, saturation: float) -> np.ndarray:
    lum = _luma(rgba)[..., None]
    out = rgba.copy()
    out[..., :3] = np.floor(np.clip(lum + (rgba[..., :3].astype(np.float64) - lum) * (1 + saturation / 100), 0, 255) + 0.5).astype(np.uint8)
    return out


def tint(rgba: np.ndarray, color: str) -> np.ndarray:
    lum = np.floor(_luma(rgba) + 0.5)
    out = rgba.copy()
    for i, c in enumerate(_hex(color)):
        out[..., i] = np.floor(lum * c / 255 + 0.5).astype(np.uint8)
    return out


def _box(op: dict, width: int, height: int) -> tuple[int, int, int, int] | None:
    """(x0, y0, x1, y1) 를 그림 안으로 자름(정수, 반올림). 넓이가 0 이면 None."""
    x0 = max(0, int(np.floor(op["x"] + 0.5)))
    y0 = max(0, int(np.floor(op["y"] + 0.5)))
    x1 = min(width, int(np.floor(op["x"] + op["w"] + 0.5)))
    y1 = min(height, int(np.floor(op["y"] + op["h"] + 0.5)))
    if x1 <= x0 or y1 <= y0:
        return None
    return x0, y0, x1, y1


def _hex(color: str) -> tuple[int, int, int]:
    return int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)


def apply_op(rgba: np.ndarray, op: dict, index: int = 0) -> np.ndarray:
    """편집 하나. 새 배열을 돌려준다(입력은 바꾸지 않음)."""
    height, width = rgba.shape[:2]
    kind = op["kind"]
    if kind == "rotate":
        return np.ascontiguousarray(np.rot90(rgba, k=-op["turns"]))
    if kind == "flip":
        return np.ascontiguousarray(rgba[:, ::-1] if op["axis"] == "h" else rgba[::-1])
    if kind == "pad":
        t, r, b, l = (int(op.get(k, 0)) for k in ("top", "right", "bottom", "left"))
        out = np.empty((height + t + b, width + l + r, 4), np.uint8)
        out[..., :3] = _hex(op.get("color", "#ffffff"))
        out[..., 3] = 255
        out[t:t + height, l:l + width] = rgba
        return out
    box = _box(op, width, height)
    if box is None:
        raise OpError(index, kind)
    x0, y0, x1, y1 = box
    if kind == "crop":
        return rgba[y0:y1, x0:x1].copy()
    out = rgba.copy()
    if kind == "region_adjust":
        lut = tone_lut(op.get("brightness", 0), op.get("contrast", 0))
        out[y0:y1, x0:x1, :3] = lut[rgba[y0:y1, x0:x1, :3]]
    elif kind == "erase":
        out[y0:y1, x0:x1, :3] = _hex(op.get("color", "#ffffff"))
        out[y0:y1, x0:x1, 3] = 255
    elif kind == "clone":
        tx = int(np.floor(op["dx"] + 0.5))
        ty = int(np.floor(op["dy"] + 0.5))
        src = rgba[y0:y1, x0:x1]
        # 붙일 자리도 그림 안으로 자름
        sx0, sy0 = max(0, -tx), max(0, -ty)
        dx0, dy0 = max(0, tx), max(0, ty)
        w = min(src.shape[1] - sx0, width - dx0)
        h = min(src.shape[0] - sy0, height - dy0)
        if w <= 0 or h <= 0:
            raise OpError(index, kind)
        out[dy0:dy0 + h, dx0:dx0 + w] = src[sy0:sy0 + h, sx0:sx0 + w]
    else:  # pragma: no cover - 스키마가 막음
        raise OpError(index, kind)
    return out


def apply_all(rgba: np.ndarray, ops: list[dict], adjust: dict) -> np.ndarray:
    """편집 목록 → 전체 보정 순서로."""
    out = rgba
    for i, op in enumerate(ops):
        out = apply_op(out, op, i)
    return apply_adjust(out, adjust)


def tone_color(color: str, adjust: dict) -> str:
    """색 하나에 보정(선 · 도형 · 글자에만 적용한 보정). 사진 픽셀과 같은 계산."""
    out = apply_adjust(np.array([[[*_hex(color), 255]]], np.uint8), adjust)
    return "#" + "".join(f"{int(v):02x}" for v in out[0, 0, :3])


def apply_adjust(out: np.ndarray, adjust: dict) -> np.ndarray:
    b, c, g = adjust.get("brightness", 0), adjust.get("contrast", 0), adjust.get("gamma", 1.0)
    lo, hi = adjust.get("black", 0), adjust.get("white", 255)
    if b or c or g != 1.0 or lo != 0 or hi != 255:
        out = out.copy()
        out[..., :3] = tone_lut(b, c, g, lo, hi)[out[..., :3]]
    if adjust.get("saturation"):
        out = saturate(out, adjust["saturation"])
    if adjust.get("grayscale"):
        out = grayscale(out)
    if adjust.get("invert"):
        out = out.copy()
        out[..., :3] = 255 - out[..., :3]
    if adjust.get("tint", "none") != "none":
        from app.imageedit.schemas import TINTS

        out = tint(out, TINTS[adjust["tint"]])
    return out


def to_rgba(array: np.ndarray) -> tuple[np.ndarray, list[str]]:
    """원본 배열 → 8비트 RGBA 와 경고 코드(16비트를 줄였는지 등)."""
    warnings: list[str] = []
    a = np.asarray(array)
    if a.dtype == np.uint16 or (a.dtype.kind in "iu" and a.dtype.itemsize >= 2):
        warnings.append("image_16bit_reduced")
        a = np.floor(np.clip(a.astype(np.float64), 0, 65535) / 257 + 0.5).astype(np.uint8)
    elif a.dtype == np.bool_:
        a = a.astype(np.uint8) * 255
    elif a.dtype != np.uint8:
        warnings.append("image_float_clipped")
        a = np.clip(a, 0, 255).astype(np.uint8)
    if a.ndim == 2:
        a = np.stack([a, a, a], axis=-1)
    if a.shape[-1] == 2:  # 흑백 + 알파
        a = np.stack([a[..., 0], a[..., 0], a[..., 0], a[..., 1]], axis=-1)
    if a.shape[-1] == 3:
        a = np.concatenate([a, np.full(a.shape[:2] + (1,), 255, np.uint8)], axis=-1)
    return np.ascontiguousarray(a[..., :4]), warnings


def png_size(data: bytes) -> tuple[int, int]:
    """PNG 머리글에 적힌 폭 · 높이."""
    return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
