"""렌더 작업 세 단계: 꾸러미 → Blender 렌더 → 영상 · 묶음 만들기."""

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
from app.render import package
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
    """2 Blender 렌더: 프레임마다 진행률을 올린다."""
    frames_dir = state["dir"] / "frames"
    shutil.rmtree(frames_dir, ignore_errors=True)
    cmd = [state["blender"], "-b", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1",
           "-P", str(SCRIPT), "--", str(state["dir"] / "package"), str(frames_dir)]

    def on_line(line: str) -> None:
        if line.startswith("SVS_FRAME "):
            done, total = (int(v) for v in line.split()[1:3])
            state["progress"](done / total, f"frame {done}/{total}")

    code, tail = _run(cmd, state, on_line)
    if code != 0:
        message = next((l[len("SVS_ERROR "):] for l in reversed(tail) if l.startswith("SVS_ERROR ")), " | ".join(tail[-5:]))
        raise DataError("render_failed", message=message[:600])
    expected = state["report"]["frames"]
    written = sorted(frames_dir.glob("frame_*.*"))
    if len(written) != expected:
        raise DataError("render_frames_missing", written=len(written), expected=expected)


def step_encode(state: dict) -> None:
    """3 결과: MP4(ffmpeg H.264) · 이미지 묶음(zip) · 한 장."""
    settings = state["settings"]
    frames_dir = state["dir"] / "frames"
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
        cmd = [_ffmpeg(), "-y", "-loglevel", "error", "-framerate", str(fps), "-i", str(frames_dir / "frame_%05d.png"),
               "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(target)]
        code, tail = _run(cmd, state, lambda _line: None)
        if code != 0 or not target.is_file():
            raise DataError("render_encode_failed", message=" | ".join(tail[-5:])[:600])
        outputs.append({"kind": "video", "filename": target.name, "size": target.stat().st_size})
        state["report"]["encoding"] = "ffmpeg libx264, CRF 18, yuv420p (4:2:0 chroma subsampling), +faststart"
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

