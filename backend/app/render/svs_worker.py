"""클라우드 GPU 서버에서 렌더 꾸러미를 그리는 작업자(표준 라이브러리만, 같은 폴더의 blender_lib.py 를 씀).

쓰는 법(서버에서):
    python svs_worker.py cloud_package.zip --blender /opt/blender/blender --device optix --start 0 --end 239 --out frames

- 꾸러미 zip 을 안전하게 풀고(절대 경로 · '..' 거부) Blender 로 구간을 그린다.
- 이미 다 그린 프레임은 건너뛴다. 실패하면 --retries 번까지 다시 돌며, 다시 돌 때도 다 그린 프레임은 그대로 둔다.
- 직접 고른 GPU(cuda · optix)가 없으면 CPU 로 대신하지 않고 멈춘다(다시 돌지 않음).
- nvidia-smi 가 있으면 1초마다 GPU 메모리를 재서 최댓값을 남긴다.
- 결과: 프레임 폴더 + worker_report.json(장치 · 프레임당 시간 · 최대 메모리 · 빠진 프레임 · 시도 기록).
"""

import argparse
import json
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent

try:  # 서버 안에서(패키지로) 읽을 때
    from app.render import blender_lib, captions
except ImportError:  # 클라우드 서버에서 혼자 실행할 때: 같은 폴더의 파일
    sys.path.append(str(HERE))
    import blender_lib  # noqa: E402
    import captions  # noqa: E402

CAPTIONED = "captioned.json"

DEVICE_EXIT = 3
TAIL = 40


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def safe_extract(archive: Path, dest: Path) -> Path:
    """zip 풀기. 절대 경로 · 드라이브 · '..' 이 든 이름은 거부한다. 꾸러미 폴더(package.json 이 있는 곳)를 돌려준다."""
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as zf:
        for info in zf.infolist():
            name = PurePosixPath(info.filename.replace("\\", "/"))
            if name.is_absolute() or ".." in name.parts or (name.parts and ":" in name.parts[0]):
                raise ValueError(f"unsafe path in archive: {info.filename}")
        zf.extractall(dest)
    found = sorted(dest.rglob("package.json"))
    if not found:
        raise ValueError("package.json not found in archive")
    return found[0].parent


class GpuMonitor:
    """nvidia-smi 로 GPU 이름 · 메모리(MB)를 1초마다 잰다. 없으면 아무것도 하지 않는다."""

    def __init__(self, command: list[str] | None = None, interval: float = 1.0):
        self.command = command or ["nvidia-smi"]
        self.interval = interval
        self.samples: list[dict] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def _sample(self) -> list[dict]:
        try:
            out = subprocess.run(
                [*self.command, "--query-gpu=name,memory.used,memory.total", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=10,
            )
        except (OSError, subprocess.SubprocessError):
            return []
        rows = []
        for line in out.stdout.strip().splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) == 3:
                try:
                    rows.append({"name": parts[0], "used_mb": float(parts[1]), "total_mb": float(parts[2])})
                except ValueError:
                    continue
        return rows

    def start(self) -> bool:
        first = self._sample()
        if not first:
            return False
        self.samples.extend(first)

        def loop() -> None:
            while not self._stop.wait(self.interval):
                self.samples.extend(self._sample())

        self._thread = threading.Thread(target=loop, daemon=True)
        self._thread.start()
        return True

    def stop(self) -> dict | None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)
        if not self.samples:
            return None
        names = sorted({s["name"] for s in self.samples})
        return {
            "names": names,
            "memory_total_mb": max(s["total_mb"] for s in self.samples),
            "memory_used_max_mb": max(s["used_mb"] for s in self.samples),
            "samples": len(self.samples),
        }


def blender_version(blender: list[str]) -> str | None:
    try:
        out = subprocess.run([*blender, "--version"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.splitlines()[0].strip() if out.stdout else None


def run_once(blender: list[str], script: Path, package_dir: Path, out: Path, start: int | None, end: int | None, device: str) -> dict:
    """Blender 를 한 번 돌리고 줄을 읽는다."""
    cmd = [*blender, "-b", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1", "-P", str(script), "--",
           str(package_dir), str(out), "--device", device, "--skip-existing"]
    if start is not None:
        cmd += ["--start", str(start)]
    if end is not None:
        cmd += ["--end", str(end)]
    result = {"started_at": now(), "seconds": [], "device": None, "peak_memory_mb": None, "skipped": 0, "tail": []}
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    for raw in proc.stdout:
        line = raw.rstrip()
        if not line:
            continue
        result["tail"] = (result["tail"] + [line])[-TAIL:]
        frame = blender_lib.parse_frame_line(line)
        if frame and "seconds" in frame:
            result["seconds"].append(frame["seconds"])
            print(f"frame {frame['index']} {frame['seconds']:.2f}s ({frame['done']}/{frame['total']})", flush=True)
        device_info = blender_lib.parse_device_line(line)
        if device_info:
            result["device"] = device_info
            print(f"device {device_info['kind']} {device_info['devices']}", flush=True)
        if line.startswith("SVS_SKIP "):
            result["skipped"] += 1
        peak = blender_lib.peak_memory_mb(line)
        if peak is not None:
            result["peak_memory_mb"] = max(peak, result["peak_memory_mb"] or 0.0)
        if line.startswith(("SVS_ERROR", "SVS_DEVICE_UNAVAILABLE")):
            print(line[:500], flush=True)
    result["code"] = proc.wait()
    result["finished_at"] = now()
    return result


def missing_frames(out: Path, total: int, start: int | None, end: int | None) -> list[int]:
    return [i for i in blender_lib.frame_range(total, start, end) if not blender_lib.frame_done(out, i)]


def run(package: Path, blender: list[str], out: Path, start: int | None, end: int | None, device: str, retries: int,
        work: Path | None = None, monitor: GpuMonitor | None = None) -> dict:
    """꾸러미(zip 또는 폴더)를 그리고 보고서를 돌려준다."""
    out.mkdir(parents=True, exist_ok=True)
    if package.is_dir():
        package_dir = package if (package / "package.json").is_file() else safe_extract_folder(package)
    else:
        package_dir = safe_extract(package, work or out.parent / "svs_package")
    script = package_dir.parent / "blender_script.py"
    if not script.is_file():
        script = HERE / "blender_script.py"
    pkg = json.loads((package_dir / "package.json").read_text(encoding="utf-8"))
    if pkg["settings"].get("profile") == "final" and not (pkg.get("cost") or {}).get("job_id"):
        raise SystemExit("This final package has no approved GPU cost job. Make it again in SVS after approving the cost.")
    total = len(pkg["frames"])
    blender_lib.frame_range(total, start, end)
    monitor = monitor or GpuMonitor()
    monitoring = monitor.start()
    report = {
        "started_at": now(),
        "blender": blender_version(blender),
        "requested": {"start": start, "end": end, "device": device, "total_frames": total},
        "settings": {k: pkg["settings"].get(k) for k in ("engine", "width", "height", "samples", "denoise", "fps")},
        "attempts": [],
    }
    seconds: list[float] = []
    for attempt in range(retries + 1):
        result = run_once(blender, script, package_dir, out, start, end, device)
        seconds += result["seconds"]
        report["attempts"].append({k: result[k] for k in ("started_at", "finished_at", "code", "skipped", "device", "peak_memory_mb")}
                                  | {"frames_rendered": len(result["seconds"]), "tail": result["tail"][-8:]})
        if result["code"] == DEVICE_EXIT:
            report["error"] = "device_unavailable"
            break
        if result["code"] == 0 and not missing_frames(out, total, start, end):
            break
    gpu = monitor.stop() if monitoring else None
    devices = [a["device"] for a in report["attempts"] if a["device"]]
    peaks = [a["peak_memory_mb"] for a in report["attempts"] if a["peak_memory_mb"] is not None]
    missing = missing_frames(out, total, start, end)
    report["captions"] = burn_captions(out, pkg["frames"])
    report["cost"] = pkg.get("cost")
    report["gpu_seconds"] = round(sum(_seconds(a["started_at"], a["finished_at"]) for a in report["attempts"]), 3)  # Blender 를 돌린 실제 시간
    report.update(
        finished_at=now(),
        device=devices[-1] if devices else None,
        frame_seconds=blender_lib.summarize_times(seconds),
        peak_memory_mb=max(peaks) if peaks else None,
        gpu=gpu,
        missing_frames=missing,
        status="completed" if not missing and "error" not in report else "failed",
    )
    return report


def _seconds(start: str, end: str) -> float:
    try:
        return max(0.0, (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds())
    except (TypeError, ValueError):
        return 0.0


def burn_captions(out: Path, frames: list[dict]) -> dict | None:
    """다 그린 프레임에 자막 얹기. 이미 얹은 번호는 captioned.json 에 적어 두어 다시 돌려도 두 번 얹지 않는다."""
    wanted = [i for i, f in enumerate(frames) if captions.needs_burn(f)]
    if not wanted:
        return None
    try:
        import PIL  # noqa: F401
    except ImportError:
        return {"status": "skipped", "reason": "Pillow is not installed (pip install pillow)"}
    marker = out / CAPTIONED
    done = set(json.loads(marker.read_text(encoding="utf-8"))) if marker.is_file() else set()
    burned = 0
    for index in wanted:
        if index in done or not blender_lib.frame_done(out, index):
            continue
        for path in out.glob(blender_lib.FRAME_PATTERN.format(index=index) + ".*"):
            captions.burn(path, frames[index].get("captions") or [], frames[index].get("overlay"))
        done.add(index)
        burned += 1
        marker.write_text(json.dumps(sorted(done)), encoding="utf-8")
    return {"status": "ok", "burned": burned, "font": captions.font_report()}


def safe_extract_folder(folder: Path) -> Path:
    found = sorted(folder.rglob("package.json"))
    if not found:
        raise ValueError("package.json not found")
    return found[0].parent


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Render an SVS package with Blender (cloud worker).")
    parser.add_argument("package", type=Path, help="cloud_package.zip or an extracted folder")
    parser.add_argument("--blender", default=shutil.which("blender") or "blender", help="path to the blender executable")
    parser.add_argument("--out", type=Path, default=Path("frames"))
    parser.add_argument("--start", type=int, default=None)
    parser.add_argument("--end", type=int, default=None)
    parser.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda", "optix"])
    parser.add_argument("--retries", type=int, default=1)
    parser.add_argument("--report", type=Path, default=None)
    args = parser.parse_args(argv)
    report = run(args.package, [args.blender], args.out, args.start, args.end, args.device, max(0, args.retries))
    target = args.report or args.out / "worker_report.json"
    target.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"status {report['status']} · frames missing {len(report['missing_frames'])} · report {target}", flush=True)
    return 0 if report["status"] == "completed" else 1


if __name__ == "__main__":
    sys.exit(main())
