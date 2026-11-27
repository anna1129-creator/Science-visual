"""이미지 → 3D 표면(지어내지 않는 방법만).

- height(높이 지도): 밝기를 높이로 바꾼다. AFM 처럼 색 막대가 높이를 뜻하는 그림에서, 색 막대의 최솟값 · 최댓값(nm)을 사용자가
  넣으면 측정값이 된다. 그 밖의 그림이면 '밝기를 높이로 바꾼 부조'일 뿐이라고 보고서에 적는다.
- outline(윤곽 세우기): 밝기 기준으로 안 · 밖을 나눠 그 모양을 정해진 두께로 세운다(그림 · 로고 · 모식도용 장식).

보이지 않는 뒷면이나 모양을 지어내지 않는다. 결과는 VTP 표면(점마다 height [nm])이고, 일반 데이터처럼 검증 · 표시 · 렌더된다.
"""

from __future__ import annotations

import io
import tempfile
from pathlib import Path

import numpy as np

MAX_SIDE = 256  # 한 변 최대 격자 수(넘으면 비율을 지켜 줄임)


class ImageError(Exception):
    def __init__(self, code: str, **params):
        super().__init__(code)
        self.code, self.params = code, params


def grid_from_image(data: bytes, *, max_side: int = MAX_SIDE, smooth_px: float = 0.0) -> np.ndarray:
    """그림 → 0~1 밝기 격자(위 → 아래 줄 순서를 아래 → 위로 뒤집어 그림과 같은 방향)."""
    from PIL import Image, ImageFilter, UnidentifiedImageError

    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except (UnidentifiedImageError, OSError) as exc:
        raise ImageError("image_unreadable") from exc
    img = img.convert("L")
    w, h = img.size
    if w < 4 or h < 4:
        raise ImageError("image_too_small")
    scale = min(1.0, max_side / max(w, h))
    if scale < 1.0:
        img = img.resize((max(4, round(w * scale)), max(4, round(h * scale))), Image.Resampling.LANCZOS)
    if smooth_px > 0:
        img = img.filter(ImageFilter.GaussianBlur(radius=smooth_px * scale))
    arr = np.asarray(img, dtype=np.float64) / 255.0
    return arr[::-1, :]


def heights(gray: np.ndarray, *, mode: str, invert: bool, height_min: float, height_max: float, threshold: float, thickness: float) -> np.ndarray:
    values = 1.0 - gray if invert else gray
    if mode == "height":
        if height_max <= height_min:
            raise ImageError("image_bad_height_range")
        return height_min + values * (height_max - height_min)
    if mode == "outline":
        if thickness <= 0:
            raise ImageError("image_bad_thickness")
        inside = values >= threshold
        if not inside.any():
            raise ImageError("image_outline_empty")
        return np.where(inside, thickness, 0.0)
    raise ImageError("image_bad_mode", mode=mode)


def surface_vtp(z: np.ndarray, width_nm: float) -> bytes:
    """높이 격자 → 표면(VTP 바이트). 가로 width_nm, 세로는 그림 비율대로, 높이는 z(nm). 가운데가 원점."""
    import pyvista as pv

    if width_nm <= 0:
        raise ImageError("image_bad_width")
    rows, cols = z.shape
    step = width_nm / (cols - 1)
    x = (np.arange(cols) - (cols - 1) / 2) * step
    y = (np.arange(rows) - (rows - 1) / 2) * step
    xx, yy = np.meshgrid(x, y)
    grid = pv.StructuredGrid(xx, yy, z.astype(np.float64))
    grid.point_data["height [nm]"] = z.ravel(order="F")
    surface = grid.extract_surface().triangulate()
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "surface.vtp"
        surface.save(path, binary=True)
        return path.read_bytes()
