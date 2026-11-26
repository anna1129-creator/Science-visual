"""최종 영상: GPU 결과 zip 가져오기 → 부분 다시 렌더가 그 자리만 바꿈 → 빠진 프레임 확인 → mp4 묶기."""

import dataclasses
import io
import zipfile

import pytest
from PIL import Image

from app.storyboard.examples import EXAMPLES
from app.storyboard.schema import Storyboard


def frames_zip(count: int, size=(32, 18), color=(10, 20, 30)) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for i in range(count):
            img = io.BytesIO()
            Image.new("RGB", size, color).save(img, "PNG")
            zf.writestr(f"frames/frame_{i:05d}.png", img.getvalue())
        zf.writestr("frames/worker_report.json", "{}")
    return buf.getvalue()


async def _package(client, app, project_id: int, **settings) -> int:
    res = await client.post(f"/projects/{project_id}/renders", json={"settings": {
        "target": "cloud_package", "output": "png", "resolution": "custom", "width": 32, "height": 18, **settings}})
    await app.state.runner.drain()
    render = (await client.get(f"/renders/{res.json()['render']['id']}")).json()
    assert render["status"] == "ready", render
    return render["id"]


@pytest.mark.asyncio
async def test_import_segments_and_encode(client, app):
    app.state.settings = dataclasses.replace(app.state.settings, blender_path=None)
    board = Storyboard.model_validate(EXAMPLES["kuzyk2012_helix"]).model_dump()
    project_id = (await client.post("/storyboard/project", json={"storyboard": board})).json()["project_id"]  # 9 초
    full = await _package(client, app, project_id, fps=4)  # 36 장
    part = await _package(client, app, project_id, fps=4, start=4.0, duration=1.0)  # 16~19 번

    first = await client.post(f"/projects/{project_id}/final/import", data={"render_id": str(full)},
                              files={"file": ("svs_frames.zip", frames_zip(30), "application/zip")})
    assert first.status_code == 200, first.text
    state = (await client.get(f"/projects/{project_id}/final")).json()
    assert state["count"] == 30 and state["expected"] == 36 and state["missing"] == [[30, 35]]
    blocked = await client.post(f"/projects/{project_id}/final/encode")
    assert blocked.status_code == 422 and blocked.json()["detail"]["code"] == "final_missing_frames"

    seg = await client.post(f"/projects/{project_id}/final/import", data={"render_id": str(part)},
                            files={"file": ("svs_frames.zip", frames_zip(4, color=(200, 0, 0)), "application/zip")})
    assert {k: seg.json()[k] for k in ("imported", "first", "last")} == {"imported": 4, "first": 16, "last": 19}  # 부분 렌더는 제자리만 바꿈
    await client.post(f"/projects/{project_id}/final/import", data={"render_id": str(full)},
                      files={"file": ("rest.zip", frames_zip(36), "application/zip")})
    # 마지막에 전체를 다시 넣으면 16~19 도 다시 전체 것으로
    await client.post(f"/projects/{project_id}/final/import", data={"render_id": str(part)},
                      files={"file": ("seg.zip", frames_zip(4, color=(200, 0, 0)), "application/zip")})
    state = (await client.get(f"/projects/{project_id}/final")).json()
    assert state["count"] == 36 and state["missing"] == []
    done = await client.post(f"/projects/{project_id}/final/encode")
    assert done.status_code == 200, done.text
    video = await client.get(f"/projects/{project_id}/final/video.mp4")
    assert video.status_code == 200 and video.content[4:8] == b"ftyp"

    other = await _package(client, app, project_id, fps=8)
    bad = await client.post(f"/projects/{project_id}/final/import", data={"render_id": str(other)},
                            files={"file": ("x.zip", frames_zip(2), "application/zip")})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "final_mismatch"
    assert (await client.delete(f"/projects/{project_id}/final")).status_code == 204
    assert (await client.get(f"/projects/{project_id}/final")).json()["count"] == 0


@pytest.mark.asyncio
async def test_import_rejects_unsafe_or_wrong_entries(client, app):
    app.state.settings = dataclasses.replace(app.state.settings, blender_path=None)
    board = Storyboard.model_validate(EXAMPLES["kuzyk2012_helix"]).model_dump()
    project_id = (await client.post("/storyboard/project", json={"storyboard": board})).json()["project_id"]
    full = await _package(client, app, project_id, fps=2)
    for name in ("../frame_00000.png", "evil.exe", "frames/frame_00099.png"):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr(name, b"x")
        res = await client.post(f"/projects/{project_id}/final/import", data={"render_id": str(full)},
                                files={"file": ("x.zip", buf.getvalue(), "application/zip")})
        assert res.status_code == 422 and res.json()["detail"]["code"] == "final_bad_entry", name
    local = await client.post(f"/projects/{project_id}/renders", json={"settings": {"target": "cloud_package", "output": "png", "still": True}})
    await app.state.runner.drain()
    still = local.json()["render"]["id"]
    res = await client.post(f"/projects/{project_id}/final/import", data={"render_id": str(still)},
                            files={"file": ("x.zip", frames_zip(1), "application/zip")})
    assert res.status_code == 422 and res.json()["detail"]["code"] == "final_not_animation"
