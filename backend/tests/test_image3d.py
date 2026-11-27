"""이미지 → 3D 표면: 높이 지도(색 막대 범위) · 윤곽 세우기, 잘못된 값 거부, VTP 데이터로 등록되어 검증까지."""

import io

import numpy as np
import pytest
from helpers import make_project
from PIL import Image

from app.image3d import service as img3d


def png(arr: np.ndarray) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(arr.astype(np.uint8)).save(buf, "PNG")
    return buf.getvalue()


def test_height_map_uses_colour_bar_range_and_keeps_orientation():
    arr = np.zeros((8, 8)); arr[0, :] = 255  # 그림의 맨 위 줄이 밝음
    gray = img3d.grid_from_image(png(arr))
    z = img3d.heights(gray, mode="height", invert=False, height_min=2.0, height_max=12.0, threshold=0.5, thickness=0)
    assert z[-1, 0] == pytest.approx(12.0) and z[0, 0] == pytest.approx(2.0)  # 위아래 방향 그대로(격자 마지막 줄 = 그림 맨 위)
    with pytest.raises(img3d.ImageError):
        img3d.heights(gray, mode="height", invert=False, height_min=5, height_max=5, threshold=0.5, thickness=0)


def test_outline_extrudes_shape_and_refuses_empty():
    arr = np.zeros((10, 10)); arr[3:7, 3:7] = 255
    gray = img3d.grid_from_image(png(arr))
    z = img3d.heights(gray, mode="outline", invert=False, height_min=0, height_max=0, threshold=0.5, thickness=20.0)
    assert set(np.unique(z)) == {0.0, 20.0}
    with pytest.raises(img3d.ImageError) as e:
        img3d.heights(np.zeros((5, 5)), mode="outline", invert=False, height_min=0, height_max=0, threshold=0.5, thickness=5)
    assert e.value.code == "image_outline_empty"


def test_large_image_is_downsampled():
    gray = img3d.grid_from_image(png(np.random.default_rng(0).integers(0, 255, (600, 900))))
    assert max(gray.shape) == img3d.MAX_SIDE


@pytest.mark.asyncio
async def test_api_registers_surface_dataset(client, app):
    project = await make_project(client, "Image 3D")
    arr = np.tile(np.linspace(0, 255, 32), (24, 1))
    res = await client.post(f"/projects/{project['id']}/image3d", files={"file": ("afm.png", png(arr), "image/png")},
                            data={"mode": "height", "width_nm": "500", "height_min_nm": "0", "height_max_nm": "8"})
    assert res.status_code == 202, res.text
    ds = res.json()["dataset"]
    assert ds["filename"] == "afm_height.vtp"
    await app.state.runner.drain()
    checked = (await client.get(f"/datasets/{ds['id']}")).json()
    assert checked["status"] == "ready", checked  # 일반 데이터처럼 검증을 통과
    assert checked["display"]["kind"] == "mesh"
    bad = await client.post(f"/projects/{project['id']}/image3d", files={"file": ("x.png", b"not an image", "image/png")}, data={"width_nm": "10"})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "image_unreadable"
