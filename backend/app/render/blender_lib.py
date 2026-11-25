"""Blender 스크립트 · 클라우드 작업자가 같이 쓰는 순수 함수(표준 라이브러리만, bpy 없음).

서버 테스트에서 바로 확인하고, 클라우드 꾸러미에는 blender_script.py · svs_worker.py 와 함께 넣는다.
"""

import json
import re
from pathlib import Path

GPU_ORDER = ("OPTIX", "CUDA", "HIP", "ONEAPI", "METAL")  # NVIDIA(OptiX · CUDA) → AMD → Intel Arc → Apple
REQUEST_TO_KIND = {"cuda": "CUDA", "optix": "OPTIX"}
FRAME_PATTERN = "frame_{index:05d}"
_PEAK = re.compile(r"Peak[:\s]+([0-9.]+)\s*([KMG])", re.IGNORECASE)
_UNIT = {"K": 1 / 1024, "M": 1.0, "G": 1024.0}


class DeviceUnavailable(Exception):
    """고른 GPU 종류가 이 컴퓨터에 없다."""


def list_gpus(prefs) -> dict[str, list[str]]:
    """Cycles 설정(bpy 의 cycles 애드온 preferences)으로 종류마다 GPU 이름. 그 종류를 못 쓰는 Blender · 컴퓨터는 빠진다."""
    found = {}
    for kind in GPU_ORDER:
        try:
            prefs.compute_device_type = kind
            prefs.refresh_devices()
        except (TypeError, RuntimeError, ValueError):
            continue
        names = [d.name for d in prefs.devices if d.type == kind]
        if names:
            found[kind] = names
    try:
        prefs.compute_device_type = "NONE"
    except (TypeError, RuntimeError, ValueError):
        pass
    return found


def parse_gpus_line(line: str) -> dict | None:
    """'SVS_GPUS {json}' 줄 → dict."""
    if not line.startswith("SVS_GPUS "):
        return None
    try:
        return json.loads(line[len("SVS_GPUS "):])
    except ValueError:
        return None


def choose_device(requested: str, available: dict[str, list[str]]) -> tuple[str, list[str]]:
    """Cycles 장치 고르기.

    available: {"OPTIX": [GPU 이름…], "CUDA": [GPU 이름…]} — CPU 는 넣지 않는다.
    auto: OPTIX → CUDA → CPU 순서. cpu: CPU. cuda · optix: 그 종류에 GPU 가 없으면 DeviceUnavailable
    (클라우드에서 몰래 CPU 로 돌아 시간 · 비용이 새지 않게, 직접 고른 장치는 대신하지 않는다).
    돌려주는 것: (종류, 장치 이름들). 종류는 "CPU" · "CUDA" · "OPTIX".
    """
    requested = requested.lower()
    if requested == "cpu":
        return "CPU", []
    if requested == "auto":
        for kind in GPU_ORDER:
            if available.get(kind):
                return kind, list(available[kind])
        return "CPU", []
    kind = REQUEST_TO_KIND.get(requested)
    if kind is None:
        raise ValueError(f"unknown device {requested}")
    if not available.get(kind):
        raise DeviceUnavailable(kind)
    return kind, list(available[kind])


def peak_memory_mb(line: str) -> float | None:
    """Blender 렌더 줄의 'Peak 123.45M' → MB. 없으면 None."""
    found = _PEAK.search(line)
    if not found:
        return None
    return float(found.group(1)) * _UNIT[found.group(2).upper()]


def frame_range(total: int, start: int | None, end: int | None) -> range:
    """그릴 프레임 번호(0부터, end 포함). 범위를 벗어나면 ValueError."""
    first = 0 if start is None else start
    last = total - 1 if end is None else end
    if not (0 <= first <= last < total):
        raise ValueError(f"frame range {first}..{last} outside 0..{total - 1}")
    return range(first, last + 1)


def frame_done(frames_dir: Path, index: int) -> bool:
    """이미 다 그린 프레임인지(이름이 맞고 비어 있지 않은 파일). 그리는 중인 파일은 tmp_ 이름이라 세지 않는다."""
    stem = FRAME_PATTERN.format(index=index)
    return any(p.stat().st_size > 0 for p in frames_dir.glob(f"{stem}.*") if p.is_file())


def frame_line(done: int, total: int, index: int, seconds: float) -> str:
    """진행 줄: 'SVS_FRAME 3 10 2 1.234' (끝낸 수 · 전체 · 프레임 번호 · 초)."""
    return f"SVS_FRAME {done} {total} {index} {seconds:.3f}"


def parse_frame_line(line: str) -> dict | None:
    """진행 줄 읽기. 예전 형식('SVS_FRAME 3 10')도 받는다."""
    if not line.startswith("SVS_FRAME "):
        return None
    parts = line.split()
    out = {"done": int(parts[1]), "total": int(parts[2])}
    if len(parts) >= 5:
        out.update(index=int(parts[3]), seconds=float(parts[4]))
    return out


def device_line(kind: str, names: list[str], engine: str) -> str:
    return "SVS_DEVICE " + json.dumps({"kind": kind, "devices": names, "engine": engine}, ensure_ascii=False)


def parse_device_line(line: str) -> dict | None:
    if not line.startswith("SVS_DEVICE "):
        return None
    return json.loads(line[len("SVS_DEVICE "):])


def summarize_times(seconds: list[float]) -> dict | None:
    """프레임 시간 요약. 첫 프레임(엔진 준비 · 셰이더 만들기)은 따로 적는다."""
    if not seconds:
        return None
    rest = seconds[1:]
    return {
        "count": len(seconds),
        "first": round(seconds[0], 3),
        "rest_mean": round(sum(rest) / len(rest), 3) if rest else None,
        "max": round(max(seconds), 3),
        "total": round(sum(seconds), 3),
    }
