"""2단계: 엔진 · 장치 고르기, 프레임 시간 · 메모리 기록, 클라우드 꾸러미, 클라우드 작업자(가짜 Blender · 실제 Blender)."""

import dataclasses
import io
import json
import sys
import zipfile
from pathlib import Path

import pytest
from helpers import make_project

from app.config import find_blender
from app.render import blender_lib, svs_worker
from app.render.schemas import RenderSettings

BLENDER = find_blender()
needs_blender = pytest.mark.skipif(BLENDER is None, reason="Blender not installed (tools/blender-*)")
FAKE_BLENDER = [sys.executable, str(Path(__file__).with_name("fake_blender.py"))]
BOX = {
    "id": "box", "name": "box", "type": "geometry", "parent_id": None,
    "material": {"base_color": "#ff0000", "roughness": 0.5, "metalness": 0.0},
    "shape": {"kind": "box", "size": [2, 2, 2]},
}
CAMERA = {"position": [0, 0, 6], "target": [0, 0, 0], "fov": 50}


# --- 순수 함수 ---

def test_choose_device_order_and_no_silent_fallback():
    both = {"OPTIX": ["RTX 4090"], "CUDA": ["RTX 4090"]}
    assert blender_lib.choose_device("auto", both) == ("OPTIX", ["RTX 4090"])
    assert blender_lib.choose_device("auto", {"OPTIX": [], "CUDA": ["L40S"]}) == ("CUDA", ["L40S"])
    assert blender_lib.choose_device("auto", {}) == ("CPU", [])
    assert blender_lib.choose_device("cpu", both) == ("CPU", [])
    assert blender_lib.choose_device("cuda", both) == ("CUDA", ["RTX 4090"])
    with pytest.raises(blender_lib.DeviceUnavailable):
        blender_lib.choose_device("optix", {"CUDA": ["old GPU"]})
    with pytest.raises(ValueError):
        blender_lib.choose_device("metal", both)


def test_peak_memory_and_lines():
    assert blender_lib.peak_memory_mb("Fra:1 Mem:12.30M (Peak 456.78M) | Time:00:01.20") == pytest.approx(456.78)
    assert blender_lib.peak_memory_mb("Fra:1 Mem:1.2G (Peak 2.5G)") == pytest.approx(2560)
    assert blender_lib.peak_memory_mb("Fra:1 Mem:512K, Peak: 768K") == pytest.approx(0.75)
    assert blender_lib.peak_memory_mb("Saved: frame.png") is None
    assert blender_lib.parse_frame_line(blender_lib.frame_line(3, 10, 7, 1.25)) == {"done": 3, "total": 10, "index": 7, "seconds": 1.25}
    assert blender_lib.parse_frame_line("SVS_FRAME 3 10") == {"done": 3, "total": 10}
    info = blender_lib.parse_device_line(blender_lib.device_line("OPTIX", ["RTX 4090"], "CYCLES"))
    assert info == {"kind": "OPTIX", "devices": ["RTX 4090"], "engine": "CYCLES"}


def test_frame_range_and_done(tmp_path):
    assert list(blender_lib.frame_range(10, None, None)) == list(range(10))
    assert list(blender_lib.frame_range(10, 3, 5)) == [3, 4, 5]
    for bad in ((10, -1, 3), (10, 5, 3), (10, 0, 10)):
        with pytest.raises(ValueError):
            blender_lib.frame_range(*bad)
    (tmp_path / "frame_00002.png").write_bytes(b"x")
    (tmp_path / "frame_00003.png").write_bytes(b"")
    (tmp_path / "tmp_frame_00004.png").write_bytes(b"x")
    assert blender_lib.frame_done(tmp_path, 2)
    assert not blender_lib.frame_done(tmp_path, 3)  # 빈 파일 = 다 그린 것이 아님
    assert not blender_lib.frame_done(tmp_path, 4)  # 그리는 중이던 tmp_ 파일


def test_summarize_times_separates_first_frame():
    summary = blender_lib.summarize_times([70.0, 2.5, 2.5, 3.0])
    assert summary == {"count": 4, "first": 70.0, "rest_mean": pytest.approx(2.667, abs=1e-3), "max": 70.0, "total": 78.0}
    assert blender_lib.summarize_times([]) is None


def test_settings_engine_device_target():
    s = RenderSettings()
    assert (s.engine, s.device, s.target) == ("cycles", "auto", "local")
    RenderSettings(engine="eevee", device="optix", target="cloud_package")
    for bad in ({"engine": "workbench"}, {"device": "metal"}, {"target": "s3"}):
        with pytest.raises(ValueError):
            RenderSettings(**bad)


# --- 작업자(가짜 Blender) ---

def make_package(folder: Path, frames: int) -> Path:
    package = folder / "svs_cloud" / "package"
    package.mkdir(parents=True)
    (package / "package.json").write_text(json.dumps({"settings": {"engine": "cycles", "width": 64, "height": 32, "samples": 1},
                                                      "frames": [{} for _ in range(frames)]}), encoding="utf-8")
    return package


class NoGpu(svs_worker.GpuMonitor):
    def _sample(self):
        return []


def test_worker_renders_range_and_reports(tmp_path):
    package = make_package(tmp_path, 6)
    out = tmp_path / "frames"
    report = svs_worker.run(package, FAKE_BLENDER, out, 1, 4, "auto", retries=0, monitor=NoGpu())
    assert report["status"] == "completed"
    assert sorted(p.name for p in out.glob("frame_*.png")) == [f"frame_{i:05d}.png" for i in (1, 2, 3, 4)]
    assert report["device"]["kind"] == "CPU"
    assert report["frame_seconds"]["count"] == 4
    assert report["peak_memory_mb"] == pytest.approx(104.0)
    assert report["blender"].startswith("Blender 4.5")
    assert report["missing_frames"] == []


def test_worker_retries_only_missing_frames(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_FAIL_AT", "3")
    package = make_package(tmp_path, 6)
    out = tmp_path / "frames"
    report = svs_worker.run(package, FAKE_BLENDER, out, None, None, "auto", retries=1, monitor=NoGpu())
    assert report["status"] == "completed"
    first, second = report["attempts"]
    assert first["code"] == 1 and first["frames_rendered"] == 3
    assert second["code"] == 0 and second["skipped"] == 3 and second["frames_rendered"] == 3
    assert len(list(out.glob("frame_*.png"))) == 6


def test_worker_stops_when_chosen_gpu_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_GPUS", "CUDA")
    package = make_package(tmp_path, 3)
    report = svs_worker.run(package, FAKE_BLENDER, tmp_path / "frames", None, None, "optix", retries=3, monitor=NoGpu())
    assert report["status"] == "failed" and report["error"] == "device_unavailable"
    assert len(report["attempts"]) == 1  # 장치가 없으면 다시 돌지 않는다
    ok = svs_worker.run(package, FAKE_BLENDER, tmp_path / "frames2", None, None, "auto", retries=0, monitor=NoGpu())
    assert ok["device"]["kind"] == "CUDA"


def test_worker_gpu_monitor_with_fake_nvidia_smi(tmp_path):
    fake = tmp_path / "smi.py"
    fake.write_text("print('NVIDIA GeForce RTX 4090, 2048, 24564')\n", encoding="utf-8")
    monitor = svs_worker.GpuMonitor([sys.executable, str(fake)], interval=0.05)
    package = make_package(tmp_path, 2)
    report = svs_worker.run(package, FAKE_BLENDER, tmp_path / "frames", None, None, "auto", retries=0, monitor=monitor)
    assert report["gpu"]["names"] == ["NVIDIA GeForce RTX 4090"]
    assert report["gpu"]["memory_used_max_mb"] == 2048 and report["gpu"]["memory_total_mb"] == 24564


def test_worker_refuses_unsafe_zip(tmp_path):
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("../evil.txt", "x")
    with pytest.raises(ValueError):
        svs_worker.safe_extract(bad, tmp_path / "out")
    worse = tmp_path / "worse.zip"
    with zipfile.ZipFile(worse, "w") as zf:
        zf.writestr("C:/evil.txt", "x")
    with pytest.raises(ValueError):
        svs_worker.safe_extract(worse, tmp_path / "out2")


# --- API ---

async def _scene(client, project_id: int, scene: dict) -> None:
    current = (await client.get(f"/projects/{project_id}")).json()
    res = await client.put(f"/projects/{project_id}/scene", json={"scene": scene, "base_revision": current["scene_revision"]})
    assert res.status_code == 200, res.text


async def _render(client, app, project_id: int, **settings) -> dict:
    res = await client.post(f"/projects/{project_id}/renders", json={"settings": settings})
    assert res.status_code == 202, res.text
    await app.state.runner.drain()
    return (await client.get(f"/renders/{res.json()['render']['id']}")).json()


@pytest.mark.asyncio
async def test_cloud_package_without_blender(client, app, tmp_path):
    """클라우드 꾸러미는 이 컴퓨터에 Blender 가 없어도 만들어지고, 작업자를 함께 넣는다."""
    app.state.settings = dataclasses.replace(app.state.settings, blender_path=None)
    project = await make_project(client, "Cloud package")
    await _scene(client, project["id"], {"objects": [BOX], "camera": CAMERA})
    render = await _render(client, app, project["id"], target="cloud_package", resolution="4k", device="optix", output="png", still=True)
    assert render["status"] == "ready", render
    assert render["outputs"][0]["kind"] == "package"
    res = await client.get(f"/renders/{render['id']}/files/cloud_package.zip")
    assert res.status_code == 200
    names = set(zipfile.ZipFile(io.BytesIO(res.content)).namelist())
    assert {"svs_cloud/blender_script.py", "svs_cloud/blender_lib.py", "svs_cloud/svs_worker.py", "svs_cloud/README.txt",
            "svs_cloud/package/package.json"} <= names
    assert any(n.endswith(".npz") for n in names)
    pkg = json.loads(zipfile.ZipFile(io.BytesIO(res.content)).read("svs_cloud/package/package.json"))
    assert (pkg["settings"]["width"], pkg["settings"]["height"], pkg["settings"]["device"]) == (3840, 2160, "optix")
    assert render["report"]["cloud"]["files"] == ["blender_script.py", "blender_lib.py", "svs_worker.py", "captions.py"]
    # 이 컴퓨터에서 그리기는 여전히 Blender 가 필요하다
    local = await client.post(f"/projects/{project['id']}/renders", json={"settings": {}})
    assert local.status_code == 503


# --- 실제 Blender ---

@pytest.fixture
def with_blender(app):
    app.state.settings = dataclasses.replace(app.state.settings, blender_path=BLENDER)
    return app


@needs_blender
@pytest.mark.asyncio
async def test_real_blender_auto_device_and_frame_stats(client, with_blender):
    project = await make_project(client, "Device auto")
    await _scene(client, project["id"], {"objects": [BOX], "camera": CAMERA, "animation": {"duration": 0.2, "fps": 10}})
    render = await _render(client, with_blender, project["id"], resolution="custom", width=32, height=32, output="png", samples=1)
    assert render["status"] == "ready", render
    stats = render["report"]["render_stats"]
    assert stats["device"] == "CPU" and stats["engine"] == "cycles"  # 이 노트북에는 GPU 가 없다
    assert stats["frame_seconds"]["count"] == 2
    assert stats["peak_memory_mb"] is None or stats["peak_memory_mb"] > 0


@needs_blender
@pytest.mark.asyncio
async def test_real_blender_refuses_missing_gpu(client, with_blender):
    project = await make_project(client, "Device optix")
    await _scene(client, project["id"], {"objects": [BOX], "camera": CAMERA})
    render = await _render(client, with_blender, project["id"], resolution="custom", width=32, height=32, output="png", still=True,
                           samples=1, device="optix")
    if render["status"] == "ready":
        pytest.skip("this machine has an OptiX GPU")
    assert render["status"] == "failed"
    assert render["error"]["code"] == "render_device_unavailable" and render["error"]["params"]["device"] == "OPTIX"


@needs_blender
@pytest.mark.asyncio
async def test_real_blender_eevee_preview(client, with_blender):
    """Eevee 미리 보기(첫 프레임은 셰이더 준비로 오래 걸린다)."""
    project = await make_project(client, "Eevee")
    await _scene(client, project["id"], {"objects": [BOX], "camera": CAMERA})
    render = await _render(client, with_blender, project["id"], resolution="custom", width=64, height=32, output="png", still=True,
                           samples=4, engine="eevee")
    assert render["status"] == "ready", render
    assert render["report"]["render_stats"]["engine"] == "eevee"
    assert render["report"]["render_stats"]["device"] == "GPU_OPENGL"


@needs_blender
@pytest.mark.asyncio
async def test_real_worker_resumes_cloud_package(client, app, tmp_path):
    """클라우드 꾸러미를 이 컴퓨터에서 작업자로 실제 그려 보기: 다 그린 프레임은 다시 그리지 않는다."""
    project = await make_project(client, "Worker")
    await _scene(client, project["id"], {"objects": [BOX], "camera": CAMERA, "animation": {"duration": 0.3, "fps": 10}})
    render = await _render(client, app, project["id"], target="cloud_package", resolution="custom", width=32, height=32,
                           output="png", samples=1, device="cpu")
    archive = tmp_path / "cloud_package.zip"
    archive.write_bytes((await client.get(f"/renders/{render['id']}/files/cloud_package.zip")).content)
    out = tmp_path / "frames"
    first = svs_worker.run(archive, [BLENDER], out, None, None, "cpu", retries=0, work=tmp_path / "work", monitor=NoGpu())
    assert first["status"] == "completed", first
    assert len(list(out.glob("frame_*.png"))) == 3
    (out / "frame_00001.png").unlink()
    second = svs_worker.run(tmp_path / "work", [BLENDER], out, None, None, "cpu", retries=0, monitor=NoGpu())
    assert second["status"] == "completed"
    assert second["attempts"][0]["skipped"] == 2 and second["attempts"][0]["frames_rendered"] == 1


class _Device:
    def __init__(self, name, kind):
        self.name, self.type, self.use = name, kind, False


class _Prefs:
    """Cycles 설정 흉내: 고를 수 있는 종류만 받고, 그 종류의 장치를 보여 준다."""

    def __init__(self, devices, supported):
        self._all, self._supported, self.devices = devices, supported, []
        self._kind = "NONE"

    @property
    def compute_device_type(self):
        return self._kind

    @compute_device_type.setter
    def compute_device_type(self, kind):
        if kind not in (*self._supported, "NONE"):
            raise TypeError(kind)
        self._kind = kind

    def refresh_devices(self):
        self.devices = [d for d in self._all if d.type == self._kind or d.type == "CPU"]


def test_list_gpus_covers_every_vendor_and_skips_missing_kinds():
    prefs = _Prefs([_Device("RX 7900", "HIP"), _Device("Arc A770", "ONEAPI"), _Device("i5", "CPU")], supported=("CUDA", "HIP", "ONEAPI"))
    found = blender_lib.list_gpus(prefs)
    assert found == {"HIP": ["RX 7900"], "ONEAPI": ["Arc A770"]}
    assert prefs.compute_device_type == "NONE"
    assert blender_lib.choose_device("auto", found) == ("HIP", ["RX 7900"])
    assert blender_lib.choose_device("auto", {"CUDA": ["RTX"], "OPTIX": ["RTX"], "HIP": ["RX"]})[0] == "OPTIX"
    assert blender_lib.choose_device("auto", {}) == ("CPU", [])


def test_parse_gpus_line():
    assert blender_lib.parse_gpus_line('SVS_GPUS {"available": {}, "auto": "CPU", "names": []}')["auto"] == "CPU"
    assert blender_lib.parse_gpus_line("Blender 4.5") is None
    assert blender_lib.parse_gpus_line("SVS_GPUS {broken") is None


@pytest.mark.asyncio
async def test_gpu_endpoint_without_blender(client, app):
    app.state.settings = dataclasses.replace(app.state.settings, blender_path=None)
    res = await client.get("/render/gpus")
    assert res.status_code == 200 and res.json() == {"blender": False, "available": {}, "auto": None, "names": []}


@needs_blender
@pytest.mark.asyncio
async def test_gpu_endpoint_with_real_blender(client, app):
    """이 노트북은 GPU 가 없어서 자동 = CPU. GPU 가 있는 컴퓨터에서는 OPTIX · CUDA 등이 나온다."""
    app.state.settings = dataclasses.replace(app.state.settings, blender_path=BLENDER)
    body = (await client.get("/render/gpus")).json()
    assert body["blender"] is True and "error" not in body, body
    assert body["auto"] in ("CPU", *blender_lib.GPU_ORDER)
    assert (body["auto"] == "CPU") == (not body["available"])
