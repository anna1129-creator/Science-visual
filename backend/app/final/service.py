"""최종 영상 모으기: GPU 서버가 그린 프레임 zip 을 프로젝트의 '최종 프레임' 자리에 넣고(부분 렌더는 그 자리만 바꿈), mp4 로 묶는다.

- 자리 = 전체 영상의 프레임 번호 = 꾸러미 보고서의 frame_offset + zip 안 번호. 같은 자리는 새 것으로 바뀐다(장면 하나 다시 렌더).
- 크기 · 초당 장 수가 처음 넣은 것과 다르면 거부한다(섞이면 영상이 깨진다).
- zip 은 frame_00000.png 같은 이름만 받고, 경로가 든 이름 · 너무 큰 파일은 거부한다.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

FRAME_NAME = re.compile(r"^(?:.*/)?frame_(\d{5,6})\.(png|tif|tiff)$", re.IGNORECASE)
MAX_FRAME_BYTES = 200 * 1024 * 1024


class FinalError(ValueError):
    def __init__(self, code: str, **params):
        super().__init__(code)
        self.code, self.params = code, params


def folder(storage_dir: Path, project_id: int) -> Path:
    return storage_dir / "final" / str(project_id)


def load_meta(base: Path) -> dict:
    path = base / "meta.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {"fps": None, "width": None, "height": None, "sources": {}}


def save_meta(base: Path, meta: dict) -> None:
    base.mkdir(parents=True, exist_ok=True)
    (base / "meta.json").write_text(json.dumps(meta), encoding="utf-8")


def import_frames(base: Path, archive: Path, *, render_id: int, report: dict) -> dict:
    """zip 의 프레임을 전체 번호 자리에 넣는다. 돌려주는 것: {"imported": 수, "first": 번호, "last": 번호}."""
    offset = report.get("frame_offset")
    if offset is None:
        raise FinalError("final_not_animation")
    meta = load_meta(base)
    fps, width, height = report["fps"], report["width"], report["height"]
    if meta["fps"] is not None and (meta["fps"], meta["width"], meta["height"]) != (fps, width, height):
        raise FinalError("final_mismatch", fps=meta["fps"], width=meta["width"], height=meta["height"])
    frames_dir = base / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    imported = []
    worker_report = None
    with zipfile.ZipFile(archive) as zf:
        entries = []
        for info in zf.infolist():
            name = info.filename.replace("\\", "/")
            if name.endswith("worker_report.json") and info.file_size < 5_000_000:
                try:
                    worker_report = json.loads(zf.read(info))
                except ValueError:
                    worker_report = None
                continue
            if info.is_dir() or name.endswith((".json", ".txt")):
                continue
            match = FRAME_NAME.match(name)
            if not match or ".." in name.split("/") or name.startswith("/") or (":" in name.split("/")[0]):
                raise FinalError("final_bad_entry", name=info.filename[:120])
            if info.file_size > MAX_FRAME_BYTES:
                raise FinalError("final_bad_entry", name=info.filename[:120])
            local = int(match.group(1))
            if local >= report.get("frames", 10**9):
                raise FinalError("final_bad_entry", name=info.filename[:120])
            entries.append((info, offset + local, match.group(2).lower()))
        if not entries:
            raise FinalError("final_no_frames")
        for info, number, ext in entries:
            for old in frames_dir.glob(f"frame_{number:06d}.*"):
                old.unlink()
            target = frames_dir / f"frame_{number:06d}.{'png' if ext == 'png' else 'tif'}"
            with zf.open(info) as src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst)
            meta["sources"][str(number)] = render_id
            imported.append(number)
    meta.update(fps=fps, width=width, height=height)
    save_meta(base, meta)
    (base / "video.mp4").unlink(missing_ok=True)  # 프레임이 바뀌었으니 예전 영상은 버림
    return {"imported": len(imported), "first": min(imported), "last": max(imported), "worker_report": worker_report}


def status(base: Path, expected: int | None) -> dict:
    """모인 프레임 수 · 빠진 구간(프레임 번호) · 영상 여부."""
    meta = load_meta(base)
    have = sorted(int(k) for k in meta["sources"])
    missing: list[list[int]] = []
    if expected:
        present = set(have)
        start = None
        for n in range(expected):
            if n not in present and start is None:
                start = n
            if n in present and start is not None:
                missing.append([start, n - 1])
                start = None
        if start is not None:
            missing.append([start, expected - 1])
    video = base / "video.mp4"
    return {"fps": meta["fps"], "width": meta["width"], "height": meta["height"], "count": len(have), "expected": expected,
            "missing": missing, "video": {"size": video.stat().st_size} if video.is_file() else None}


def encode(base: Path, ffmpeg: str, expected: int) -> dict:
    """빠진 프레임이 없을 때만 mp4(H.264 high, slow, CRF 14, film, yuv420p, +faststart)."""
    state = status(base, expected)
    if state["count"] == 0:
        raise FinalError("final_no_frames")
    if state["missing"]:
        raise FinalError("final_missing_frames", first=state["missing"][0][0], ranges=len(state["missing"]))
    frames_dir = base / "frames"
    ext = "png" if any(frames_dir.glob("frame_*.png")) else "tif"
    target = base / "video.mp4"
    cmd = [ffmpeg, "-y", "-loglevel", "error", "-framerate", str(state["fps"]), "-start_number", "0", "-i", str(frames_dir / f"frame_%06d.{ext}"),
           "-frames:v", str(expected), "-c:v", "libx264", "-preset", "slow", "-crf", "14", "-tune", "film", "-profile:v", "high",
           "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(target)]
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    done = subprocess.run(cmd, capture_output=True, text=True, creationflags=flags)
    if done.returncode != 0 or not target.is_file():
        raise FinalError("final_encode_failed", message=(done.stderr or "")[-400:])
    return {"size": target.stat().st_size, "encoding": "libx264 high, preset slow, CRF 14, tune film, yuv420p, +faststart"}
