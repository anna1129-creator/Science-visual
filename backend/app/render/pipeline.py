"""렌더 작업 세 단계: 꾸러미 → Blender 렌더 → 영상 · 묶음 만들기."""

import json
import queue
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path

from app.datasets.issues import DataError
from app.db import Database, utcnow
from app.jobs.runner import Hooks, JobCancelled, Step
from app.render import blender_lib, captions, package
from app.render.models import Render

SCRIPT = Path(__file__).with_name("blender_script.py")
CANCEL_POLL = 1.5
TAIL = 40


def _ffmpeg() -> str:
    """imageio-ffmpeg 에 들어 있는 ffmpeg."""
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def step_package(state: dict) -> None:
    """1 꾸러미: 장면 → package.json + 조각."""
    out = state["dir"] / "package"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    state["report"] = package.build(state["plan"], out, state["settings"], state["triangle_limit"], progress=lambda f: state["progress"](f))
    if state.get("publication"):
        state["report"]["publication"] = state["publication"]


def _run(cmd: list[str], state: dict, on_line) -> tuple[int, list[str]]:
    """프로그램 실행. 줄을 읽으며 취소 요청을 보고, 취소면 프로세스를 끝낸다."""
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", creationflags=flags)
    lines: queue.Queue = queue.Queue()

    def pump() -> None:
        for line in proc.stdout:
            lines.put(line.rstrip())
        lines.put(None)

    threading.Thread(target=pump, daemon=True).start()
    tail: list[str] = []
    last_check = time.monotonic()
    while True:
        try:
            line = lines.get(timeout=CANCEL_POLL)
        except queue.Empty:
            line = ""
        if line is None:
            break
        if line:
            tail = (tail + [line])[-TAIL:]
            on_line(line)
        if time.monotonic() - last_check >= CANCEL_POLL:
            last_check = time.monotonic()
            if state["cancelled"]():
                proc.kill()
                proc.wait()
                raise JobCancelled()
    return proc.wait(), tail


def step_render(state: dict) -> None:
    """2 Blender 렌더: 프레임마다 진행률 · 걸린 시간, 쓴 장치, Blender 가 알린 최대 메모리를 보고서에 남긴다."""
    frames_dir = state["dir"] / "frames"
    shutil.rmtree(frames_dir, ignore_errors=True)
    settings = state["settings"]
    cmd = [state["blender"], "-b", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1",
           "-P", str(SCRIPT), "--", str(state["dir"] / "package"), str(frames_dir), "--device", settings.get("device", "auto")]
    stats = {"engine": settings.get("engine", "cycles"), "device": None, "devices": [], "seconds": [], "peak_memory_mb": None}

    def on_line(line: str) -> None:
        frame = blender_lib.parse_frame_line(line)
        if frame:
            state["progress"](frame["done"] / frame["total"], f"frame {frame['done']}/{frame['total']}")
            if "seconds" in frame:
                stats["seconds"].append(frame["seconds"])
        device = blender_lib.parse_device_line(line)
        if device:
            stats["device"], stats["devices"] = device["kind"], device["devices"]
        peak = blender_lib.peak_memory_mb(line)
        if peak is not None:
            stats["peak_memory_mb"] = max(peak, stats["peak_memory_mb"] or 0.0)

    code, tail = _run(cmd, state, on_line)
    state["report"]["render_stats"] = {
        "engine": stats["engine"],
        "device": stats["device"],
        "devices": stats["devices"],
        "frame_seconds": blender_lib.summarize_times(stats["seconds"]),
        "peak_memory_mb": round(stats["peak_memory_mb"], 1) if stats["peak_memory_mb"] is not None else None,
        "peak_memory_source": "Blender render statistics (Peak)",
    }
    unavailable = next((l.split()[1] for l in tail if l.startswith("SVS_DEVICE_UNAVAILABLE ")), None)
    if unavailable:
        raise DataError("render_device_unavailable", device=unavailable)
    if code != 0:
        message = next((l[len("SVS_ERROR "):] for l in reversed(tail) if l.startswith("SVS_ERROR ")), " | ".join(tail[-5:]))
        raise DataError("render_failed", message=message[:600])
    expected = state["report"]["frames"]
    written = sorted(frames_dir.glob("frame_*.*"))
    if len(written) != expected:
        raise DataError("render_frames_missing", written=len(written), expected=expected)


WORKER_FILES = ("blender_script.py", "blender_lib.py", "svs_worker.py", "captions.py")
WORKER_README = """SVS cloud render package

1. Copy this zip to the GPU server (Blender 4.5 LTS installed, Python 3.10+).
2. Run:
   python svs_cloud/svs_worker.py cloud_package.zip --blender /path/to/blender --device optix --out frames
   (split long renders: --start 0 --end 239, then --start 240 --end 479 ...)
   Captions are drawn on the frames after rendering when Pillow is installed (pip install pillow);
   otherwise the report says so and the frames have no captions.
3. Zip the frames folder (zip -r svs_frames.zip frames) and bring it back: SVS editor → Timeline → Final video → choose this package → Bring in.
   Rented GPU server: cloud/gpu_server.sh in the SVS repository does steps 1–3 in one command.

The package holds meshes, colours, camera and lights only (no papers, no source data files).
Frames already rendered are skipped; a failed range can simply be run again.
"""


def step_bundle(state: dict) -> None:
    """2' 클라우드 꾸러미: package/ + Blender 스크립트 + 작업자 → cloud_package.zip (여기서는 그리지 않는다)."""
    target = state["dir"] / "cloud_package.zip"
    package_dir = state["dir"] / "package"
    here = Path(__file__).parent
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(package_dir.iterdir()):
            zf.write(path, f"svs_cloud/package/{path.name}")
        for name in WORKER_FILES:
            zf.write(here / name, f"svs_cloud/{name}")
        zf.writestr("svs_cloud/README.txt", WORKER_README)
    shutil.rmtree(package_dir, ignore_errors=True)
    state["outputs"] = [{"kind": "package", "filename": target.name, "size": target.stat().st_size}]
    state["report"]["cloud"] = {
        "files": list(WORKER_FILES),
        "command": "python svs_cloud/svs_worker.py cloud_package.zip --blender <path> --device optix --out frames",
    }


def step_encode(state: dict) -> None:
    """3 결과: MP4(ffmpeg H.264) · 이미지 묶음(zip) · 한 장."""
    settings = state["settings"]
    frames_dir = state["dir"] / "frames"
    package_json = state["dir"] / "package" / "package.json"
    if package_json.is_file():
        planned = json.loads(package_json.read_text(encoding="utf-8"))["frames"]
        if any(captions.needs_burn(f) for f in planned):
            state["report"]["captions_burned"] = captions.burn_frames(frames_dir, planned)
    frames = sorted(frames_dir.glob("frame_*.*"))
    outputs = []
    if settings["still"]:
        ext = frames[0].suffix
        target = state["dir"] / f"image{ext}"
        shutil.move(frames[0], target)
        outputs.append({"kind": "image", "filename": target.name, "size": target.stat().st_size})
    elif settings["output"] == "mp4":
        target = state["dir"] / "video.mp4"
        fps = state["report"]["fps"]
        final = settings.get("profile") == "final"
        crf, preset = ("14", "slow") if final else ("18", "medium")
        cmd = [_ffmpeg(), "-y", "-loglevel", "error", "-framerate", str(fps), "-i", str(frames_dir / "frame_%05d.png"),
               "-c:v", "libx264", "-preset", preset, "-crf", crf, *(["-tune", "film"] if final else []), "-profile:v", "high",
               "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(target)]
        code, tail = _run(cmd, state, lambda _line: None)
        if code != 0 or not target.is_file():
            raise DataError("render_encode_failed", message=" | ".join(tail[-5:])[:600])
        outputs.append({"kind": "video", "filename": target.name, "size": target.stat().st_size})
        state["report"]["encoding"] = f"ffmpeg libx264 high, preset {preset}, CRF {crf}{', tune film' if final else ''}, yuv420p (4:2:0), +faststart"
    else:
        target = state["dir"] / "frames.zip"
        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_STORED) as zf:
            for frame in frames:
                zf.write(frame, frame.name)
        outputs.append({"kind": "frames", "filename": target.name, "size": target.stat().st_size})
    shutil.rmtree(frames_dir, ignore_errors=True)
    for piece in (state["dir"] / "package").glob("*.npz"):
        piece.unlink()
    state["outputs"] = outputs


STEPS = [Step("package", step_package), Step("render", step_render), Step("encode", step_encode)]
CLOUD_STEPS = [Step("package", step_package), Step("bundle", step_bundle)]


def steps_for(settings: dict) -> list[Step]:
    """이 컴퓨터에서 그리면 꾸러미 → 렌더 → 영상, 클라우드 꾸러미면 꾸러미 → 묶기(그리지 않음)."""
    return CLOUD_STEPS if settings.get("target") == "cloud_package" else STEPS


def hooks_for(db: Database, render_id: int) -> Hooks:
    """작업이 끝나면 렌더 줄에 결과 쓰기."""

    async def finish(status: str, **fields) -> None:
        async with db.sessions() as session:
            render = await session.get(Render, render_id)
            if render is None:
                return
            render.status = status
            render.finished_at = utcnow()
            for name, value in fields.items():
                setattr(render, name, value)
            await session.commit()

    async def on_success(state: dict) -> None:
        await finish("ready", report=state.get("report"), outputs=state.get("outputs", []))

    async def on_failure(state: dict, error: dict) -> None:
        await finish("failed", report=state.get("report"), error=error)

    async def on_cancel(state: dict) -> None:
        shutil.rmtree(state["dir"] / "frames", ignore_errors=True)
        await finish("cancelled", report=state.get("report"))

    return Hooks(on_success, on_failure, on_cancel)


def blender_version(path: str | None) -> str | None:
    """'Blender 4.5.16 LTS' 같은 첫 줄. 못 읽으면 None."""
    if not path:
        return None
    try:
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        out = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=60, creationflags=flags)
        return out.stdout.splitlines()[0].strip() if out.stdout else None
    except (OSError, subprocess.SubprocessError):
        return None


def ffmpeg_version() -> str | None:
    """ffmpeg 첫 줄."""
    try:
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        out = subprocess.run([_ffmpeg(), "-version"], capture_output=True, text=True, timeout=30, creationflags=flags)
        return out.stdout.split(" Copyright")[0].strip()
    except (OSError, subprocess.SubprocessError, ImportError):
        return None

