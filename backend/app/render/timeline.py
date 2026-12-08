"""타임라인 계산: 시각 t 에서 카메라 · 물체 · 색 범위 · 데이터 단계.

화면(TypeScript features/editor/animation/evaluate.ts)과 같은 규칙이다. 두 쪽 테스트가 같은 값을 확인한다.
- 카메라 · 물체 · 색 범위는 키 사이를 보간한다(보기 설정이므로).
- 보임(visible)은 앞 키 값을 유지한다.
- 데이터 단계는 보간하지 않는다. 그 시각까지 지난 실제 단계를 보여 준다.
"""

import math

EPS = 1e-9


def frame_times(duration: float, fps: int) -> list[float]:
    """프레임마다 시각. 0 부터 1/fps 간격, 길이를 넘지 않는다."""
    count = max(1, round(duration * fps))
    return [i / fps for i in range(count)]


def ease(u: float, mode: str) -> float:
    """보간 비율. smooth 는 smoothstep(양 끝에서 천천히). spline 은 카메라만 곡선이고 나머지는 smooth 와 같다."""
    u = min(1.0, max(0.0, u))
    return u * u * (3 - 2 * u) if mode in ("smooth", "spline") else u


def hermite(p0: float, p1: float, m0: float, m1: float, h: float, u: float) -> float:
    """3차 에르미트: 두 키 값 p0 · p1, 기울기(초당) m0 · m1, 구간 길이 h, 비율 u."""
    u2, u3 = u * u, u * u * u
    return (2 * u3 - 3 * u2 + 1) * p0 + (u3 - 2 * u2 + u) * h * m0 + (-2 * u3 + 3 * u2) * p1 + (u3 - u2) * h * m1


def spline_at(keys: list[dict], t: float, field: str) -> list[float] | float:
    """시간 간격이 고르지 않은 캣멀-롬 곡선. 가운데 키의 기울기 = (다음 − 앞)/(시간 차), 처음 · 끝 키는 기울기 0(천천히 출발 · 도착)."""
    ordered = sorted(keys, key=lambda k: k["time"])
    if t <= ordered[0]["time"]:
        return ordered[0][field]
    if t >= ordered[-1]["time"]:
        return ordered[-1][field]
    i = next(j for j in range(len(ordered) - 1) if ordered[j]["time"] <= t < ordered[j + 1]["time"])

    def slope(j: int):
        if j == 0 or j == len(ordered) - 1:
            return None
        a, b = ordered[j - 1], ordered[j + 1]
        return [(y - x) / (b["time"] - a["time"]) for x, y in zip(_vec(a[field]), _vec(b[field]))]

    a, b = ordered[i], ordered[i + 1]
    h = b["time"] - a["time"]
    u = (t - a["time"]) / h
    pa, pb = _vec(a[field]), _vec(b[field])
    ma, mb = slope(i) or [0.0] * len(pa), slope(i + 1) or [0.0] * len(pa)
    out = [hermite(x0, x1, s0, s1, h, u) for x0, x1, s0, s1 in zip(pa, pb, ma, mb)]
    return out if isinstance(a[field], list) else out[0]


def _vec(value) -> list[float]:
    return list(value) if isinstance(value, list) else [value]


def bracket(keys: list[dict], t: float) -> tuple[dict, dict, float] | None:
    """t 를 감싸는 두 키와 비율(0~1). 처음 앞 · 끝 뒤는 끝 키를 그대로."""
    if not keys:
        return None
    ordered = sorted(keys, key=lambda k: k["time"])
    if t <= ordered[0]["time"]:
        return ordered[0], ordered[0], 0.0
    if t >= ordered[-1]["time"]:
        return ordered[-1], ordered[-1], 0.0
    for a, b in zip(ordered, ordered[1:]):
        if a["time"] <= t < b["time"]:
            return a, b, (t - a["time"]) / (b["time"] - a["time"])
    return ordered[-1], ordered[-1], 0.0


def lerp(a: float, b: float, u: float) -> float:
    """직선 보간."""
    return a + (b - a) * u


def lerp3(a: list[float], b: list[float], u: float) -> list[float]:
    """세 값 보간."""
    return [lerp(x, y, u) for x, y in zip(a, b)]


def camera_at(animation: dict, t: float, fallback: dict | None) -> dict | None:
    """카메라. 키가 없으면 저장된 카메라."""
    found = bracket(animation.get("camera", []), t)
    if found is None:
        return fallback
    if animation.get("interpolation") == "spline" and len(animation["camera"]) > 2:
        keys = animation["camera"]
        return {"position": spline_at(keys, t, "position"), "target": spline_at(keys, t, "target"), "fov": spline_at(keys, t, "fov")}
    a, b, u = found
    u = ease(u, animation.get("interpolation", "smooth"))
    return {"position": lerp3(a["position"], b["position"], u), "target": lerp3(a["target"], b["target"], u), "fov": lerp(a["fov"], b["fov"], u)}


def object_at(track: dict | None, obj: dict, t: float, mode: str) -> dict:
    """물체 표시 상태: 위치 · 회전 · 크기 · 불투명도 · 보임."""
    base = {
        "position": list(obj["transform"]["position"]),
        "rotation": list(obj["transform"]["rotation"]),
        "scale": list(obj["transform"]["scale"]),
        "opacity": obj.get("opacity", 1.0),
        "visible": obj.get("visible", True),
    }
    found = bracket(track.get("transform", []) if track else [], t)
    if found is None:
        state = base
    else:
        a, b, u = found
        u = ease(u, mode)
        state = {
            "position": lerp3(a["position"], b["position"], u),
            "rotation": lerp3(a["rotation"], b["rotation"], u),
            "scale": lerp3(a["scale"], b["scale"], u),
            "opacity": lerp(a["opacity"], b["opacity"], u),
            "visible": a["visible"],
        }
    spin = (track or {}).get("spin")
    if spin:
        state["rotation"][spin.get("axis", 1)] += spin_angle(spin, t)
    return state


def spin_angle(spin: dict, t: float) -> float:
    """일정한 속도 회전으로 더해지는 각도(도). start 전에는 0, end 뒤에는 end 의 값에 머문다."""
    start = spin.get("start", 0.0)
    end = spin.get("end")
    elapsed = max(0.0, (min(t, end) if end is not None else t) - start)
    return spin.get("deg_per_s", 0.0) * elapsed


def grow_at(track: dict | None, t: float, mode: str) -> float | None:
    """자라나기 반지름(키가 없으면 None = 다 보임)."""
    found = bracket(track.get("grow", []) if track else [], t)
    if found is None:
        return None
    a, b, u = found
    return lerp(a["radius"], b["radius"], ease(u, mode))


def range_at(track: dict | None, t: float, mode: str) -> tuple[float, float] | None:
    """색 범위 키가 있으면 그 시각의 범위."""
    found = bracket(track.get("color_range", []) if track else [], t)
    if found is None:
        return None
    a, b, u = found
    u = ease(u, mode)
    return lerp(a["min"], b["min"], u), lerp(a["max"], b["max"], u)


def data_step(data_time: dict, t: float, count: int, own: int) -> int:
    """그 시각에 보여 줄 실제 데이터 단계. 꺼져 있으면 물체에 저장된 단계."""
    if count <= 1:
        return 0
    if not data_time.get("enabled"):
        return min(max(own, 0), count - 1)
    start = min(data_time.get("start_step", 0), count - 1)
    index = start + math.floor(t * data_time["steps_per_second"] + EPS)
    if index <= count - 1:
        return index
    if data_time.get("loop"):
        return start + (index - start) % (count - start)
    return count - 1
