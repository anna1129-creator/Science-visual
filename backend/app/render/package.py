"""렌더 꾸러미: 저장된 장면 → Blender 가 읽을 package.json + 조각(npz).

- 데이터 값은 표시 파일(npz)에 있는 그대로 쓰고, 색은 Blender 안에서 같은 색 지도 표로 칠한다(값 → 색표).
- 점은 작은 구, 선은 관, 화살표는 원뿔로 바꾼다. 크기는 첫 프레임 카메라에서 화면 픽셀 크기를 맞춘 값이다.
- 볼륨 · 경계 상자 · 단면 보기는 아직 Blender 로 그리지 않고 보고서에 적는다.
"""

import json
import math
from pathlib import Path

import numpy as np

from app.chiral import builders as chiral_builders
from app.chiral import optics
from app.chiral.router import BuildIn as ChiralBuild
from app.datasets.issues import DataError
from app.render import captions, colors, geometry, particles, timeline

PARTICLE_PIXELS = 3.0
BOND_RADIUS = 0.08
DEFAULT_SUN = {"direction": [-5.0, -10.0, -7.0], "color": "#ffffff", "intensity": 1.4}
DEFAULT_AMBIENT = {"sky": "#ffffff", "ground": "#30343a", "intensity": 0.9}
PRESETS = {"1080p": (1920, 1080), "2k": (2560, 1440), "4k": (3840, 2160)}


def resolution(settings: dict) -> tuple[int, int]:
    """해상도 이름 → 픽셀."""
    if settings["resolution"] in PRESETS:
        return PRESETS[settings["resolution"]]
    return settings["width"], settings["height"]


def effective_component(components: int, component):
    """화면 effectiveComponent 와 같다: 벡터에서 성분을 안 골랐으면 크기."""
    if components == 1:
        return None
    if component is None or (isinstance(component, int) and component >= components):
        return "magnitude"
    return component


def pick(values: np.ndarray, components: int, component) -> np.ndarray:
    """색을 칠할 한 줄 값."""
    values = np.asarray(values, dtype=np.float64).reshape(len(values), -1)
    comp = effective_component(components, component)
    if comp is None:
        return values[:, 0]
    if comp == "magnitude":
        return np.sqrt(np.sum(values**2, axis=1))
    return values[:, int(comp)]


def data_range(stats: dict, comp) -> tuple[float, float] | None:
    """통계의 최소 · 최대."""
    if comp == "magnitude":
        mag = stats.get("magnitude") or {}
        lo, hi = mag.get("min"), mag.get("max")
    else:
        c = comp or 0
        lo, hi = stats["min"][c], stats["max"][c]
    return None if lo is None or hi is None else (float(lo), float(hi))


def color_range(stats: dict, components: int, binding: dict) -> tuple[float, float]:
    """화면 colorRange 와 같다: 직접 지정이면 그것, 아니면 통계 범위, 없으면 0~1."""
    rng = binding["range"]
    if rng["mode"] == "custom" and rng["min"] is not None and rng["max"] is not None:
        return float(rng["min"]), float(rng["max"])
    return data_range(stats, effective_component(components, binding["component"])) or (0.0, 1.0)


def _legend(obj: dict, variable: dict | None, meta: dict | None, rng) -> dict | None:
    """색 막대에 쓸 정보: 변수 이름 · 성분 · 단위 · 색 지도 · 범위(값 그대로)."""
    if not variable or not rng:
        return None
    binding = obj["data"]
    key = binding["variable"]
    meta_var = next((v for v in (meta or {}).get("variables", []) if v["key"] == key), None)
    comp = effective_component(variable["components"], binding["component"])
    return {
        "object_id": obj["id"],
        "object": obj["name"],
        "variable": key.partition(":")[2] or key,
        "component": comp,
        "unit": (meta_var or {}).get("unit"),
        "colormap": binding["color_map"],
        "range": [float(rng[0]), float(rng[1])],
        "range_mode": binding["range"]["mode"],
    }


def resolve(binding: dict, meta: dict | None, display: dict, series_stats: dict | None = None, derived: bool = False) -> dict | None:
    """색을 칠할 변수(화면 resolveVariable 과 같은 규칙). 없으면 None(단색)."""
    key = binding.get("variable")
    if not key:
        return None
    meta_var = next((v for v in (meta or {}).get("variables", []) if v["key"] == key), None)
    shown = next((v for v in display.get("variables", []) if v["key"] == key), None)
    if shown is None:
        return None
    if derived:
        stats = meta_var if meta_var and meta_var["components"] == shown["components"] else shown
        return {"index": shown["index"], "components": shown["components"], "association": shown["association"], "stats": stats}
    if meta_var is None:
        return None
    stats = (series_stats or {}).get(key) or meta_var
    return {"index": shown["index"], "components": meta_var["components"], "association": shown["association"], "stats": stats}


class Builder:
    """조각 파일 쓰기 · 개수 세기."""

    def __init__(self, out: Path, triangle_limit: int):
        self.detail = False  # 최종 프로필: 모양을 더 촘촘히 계산
        self.out = out
        self.pieces: list[dict] = []
        self.triangles = 0
        self.limit = triangle_limit
        self.warnings: list[dict] = []
        self.legends: dict[str, dict] = {}
        self.materials: dict[str, dict] = {}
        self.local_bounds: dict[str, list[np.ndarray]] = {}

    def legend(self, obj: dict, variable: dict | None, meta: dict | None, rng) -> None:
        """물체마다 색 막대 정보 하나(첫 단계 기준)."""
        found = _legend(obj, variable, meta, rng)
        if found and obj["id"] not in self.legends:
            self.legends[obj["id"]] = found

    def warn(self, code: str, **params) -> None:
        """보고서 경고(같은 것은 한 번)."""
        item = {"code": code, "params": params}
        if item not in self.warnings:
            self.warnings.append(item)

    def add(self, object_id: str, step: int | None, mesh: geometry.Mesh, origin, material: dict,
            vertex_values: np.ndarray | None = None, face_values: np.ndarray | None = None,
            vertex_colors: np.ndarray | None = None, extra: dict | None = None) -> dict | None:
        """조각 하나 저장."""
        verts, faces, _ = mesh
        if len(faces) == 0:
            return None
        lo = np.asarray(verts, np.float64).min(axis=0) + np.asarray(origin, np.float64)
        hi = np.asarray(verts, np.float64).max(axis=0) + np.asarray(origin, np.float64)
        box = self.local_bounds.setdefault(object_id, [lo, hi])
        box[0], box[1] = np.minimum(box[0], lo), np.maximum(box[1], hi)
        self.triangles += len(faces)
        if self.triangles > self.limit:
            raise DataError("render_too_large", triangles=self.triangles, limit=self.limit)
        name = f"piece_{len(self.pieces):04d}.npz"
        arrays = {"positions": np.asarray(verts, np.float32), "faces": np.asarray(faces, np.int32)}
        domain = None
        if vertex_values is not None or face_values is not None:
            values = np.asarray(vertex_values if vertex_values is not None else face_values, np.float64)
            nan = ~np.isfinite(values)
            arrays["values"] = np.where(nan, 0.0, values).astype(np.float32)
            arrays["nan"] = nan.astype(np.float32)
            domain = "POINT" if vertex_values is not None else "FACE"
        if vertex_colors is not None:
            arrays["colors"] = np.asarray(vertex_colors, np.float32)
        np.savez(self.out / name, **arrays)
        piece = {"file": name, "object": object_id, "step": step, "origin": [float(v) for v in origin], "domain": domain, "material": material}
        if extra:
            piece.update(extra)
        self.pieces.append(piece)
        return piece


def _rgb(hex_color: str) -> list[float]:
    return list(colors.hex_to_rgb(hex_color))


def _solid(obj: dict) -> dict:
    m = obj["material"]
    return {"kind": "solid", "color": _rgb(m["base_color"]), "roughness": m["roughness"], "metalness": m["metalness"]}


def _metal(b: "Builder", obj: dict, metal: str) -> dict:
    """측정 굴절률(n, k)로 물리 도체 재질. 쓴 금속과 출처는 보고서에."""
    c = optics.conductor(metal)
    b.materials[metal] = {k: c[k] for k in ("metal", "wavelengths_nm", "n", "k", "reflectance", "source")}
    return {**_solid(obj), "kind": "metal", "metal": metal, "n": c["n"], "k": c["k"], "source": c["source"]}


def _mapped(obj: dict, binding: dict) -> dict:
    m = obj["material"]
    return {
        "kind": "map",
        "colormap": binding["color_map"],
        "lut": [list(c) for c in colors.lut(binding["color_map"])],
        "nan_color": list(colors.NAN_COLOR),
        "roughness": m["roughness"],
        "metalness": m["metalness"],
    }


def _load(path: Path):
    if not path.is_file():
        raise DataError("render_display_missing")
    return np.load(path)


def _data_piece(b: Builder, obj: dict, step: int | None, display: dict, data, variable: dict | None, rows: np.ndarray | None,
                radii: dict, kind: str) -> tuple[float, float] | None:
    """표시 파일 하나 → 조각. 색 범위를 돌려준다(단색이면 None)."""
    binding = obj["data"]
    positions = np.asarray(data["positions"], np.float64)
    rng = color_range(variable["stats"], variable["components"], binding) if variable else None
    values = None
    if variable is not None and f"v{variable['index']}" in data:
        values = pick(np.asarray(data[f"v{variable['index']}"]), variable["components"], binding["component"])
    material = _mapped(obj, binding) if values is not None else _solid(obj)
    origin = display.get("origin") or [0.0, 0.0, 0.0]
    if kind == "mesh":
        faces = np.asarray(data["triangles"], np.int64)
        mesh = (positions, faces, np.arange(len(positions)))
        if values is not None and variable["association"] == "cell":
            b.add(obj["id"], step, mesh, origin, material, face_values=values)
        else:
            b.add(obj["id"], step, mesh, origin, material, vertex_values=values)
    elif kind == "points":
        if rows is not None:
            positions = positions[rows]
            values = values[rows] if values is not None else None
        mesh = geometry.spheres(positions, radii["point"] * binding.get("point_size", 1.0) / 2)
        b.add(obj["id"], step, mesh, origin, material, vertex_values=values[mesh[2]] if values is not None else None)
    elif kind == "lines":
        mesh = geometry.lines(positions, np.asarray(data["segments"]), radii["line"] * binding.get("line_width", 2.0) / 2)
        b.add(obj["id"], step, mesh, origin, material, vertex_values=values[mesh[2]] if values is not None else None)
    elif kind == "glyphs":
        vectors = np.asarray(data["v0"], np.float64)
        bounds = display.get("bounds")
        diagonal = math.dist((bounds[0], bounds[2], bounds[4]), (bounds[1], bounds[3], bounds[5])) if bounds else 0
        base = (diagonal or 1) / 20 * binding.get("glyph_scale", 1.0) if bounds else binding.get("glyph_scale", 1.0)
        max_mag = ((variable or {}).get("stats", {}).get("magnitude") or {}).get("max") or 1.0
        mesh = geometry.arrows(positions, vectors, max_mag, base)
        b.add(obj["id"], step, mesh, origin, material, vertex_values=values[mesh[2]] if values is not None else None)
    return rng if values is not None else None


def _bond_sticks(positions: np.ndarray, bonds: np.ndarray, orders: np.ndarray) -> list[tuple[np.ndarray, np.ndarray, float]]:
    """화면 bondSticks 와 같은 규칙: 단일 1개, 이중 2개, 삼중 3개, 방향족 굵은 것 + 가는 것."""
    sticks = []
    for (a, b_), order in zip(bonds.reshape(-1, 2), orders):
        start, end = positions[a], positions[b_]
        count = 3 if order >= 2.5 else 2 if order >= 1.25 else 1
        if count == 1:
            sticks.append((start, end, BOND_RADIUS))
            continue
        d = end - start
        d = d / (np.linalg.norm(d) or 1)
        side = geometry._perpendicular(d)
        gap = BOND_RADIUS * 2.2
        shifts = [-gap / 2, gap / 2] if count == 2 else [-gap, 0, gap]
        for i, s in enumerate(shifts):
            thin = 1.25 < order < 1.75 and i == 1
            radius = (0.6 if count == 2 else 0.5) * BOND_RADIUS * (0.6 if thin else 1)
            sticks.append((start + side * s, end + side * s, radius))
    return sticks


def _molecule(b: Builder, obj: dict, display: dict, data) -> None:
    """원자 공(원소 색) + 결합 막대(회색)."""
    positions = np.asarray(data["positions"], np.float64)
    elements = np.asarray(data["elements"]).astype(int)
    origin = display.get("origin") or [0.0, 0.0, 0.0]
    radii = np.array([colors.ball_radius(z) for z in elements])
    mesh = geometry.spheres(positions, radii, level=2)
    rgb = np.array([colors.hex_to_rgb(colors.element_color(z)) for z in elements])
    m = obj["material"]
    b.add(obj["id"], None, mesh, origin, {"kind": "colors", "roughness": m["roughness"], "metalness": m["metalness"]}, vertex_colors=rgb[mesh[2]])
    sticks = _bond_sticks(positions, np.asarray(data["bonds"]), np.asarray(data["orders"]))
    parts = [geometry.tube(np.array([s, e]), r, sides=10) for s, e, r in sticks]
    bond_mesh = geometry.merge(parts)
    b.add(obj["id"], None, bond_mesh, origin, {"kind": "solid", "color": _rgb(colors.BOND_COLOR), "roughness": 0.5, "metalness": 0.0})


PART_FINISH = {"metal": (0.28, 1.0), "glossy": (0.22, 0.0), "matte": (0.7, 0.0)}


def _part_material(b: Builder, obj: dict, look: dict) -> tuple[dict, float]:
    """조립 구조 부품의 재질과 불투명도: 잰 금속은 물리 도체, 투명한 것은 유리, 나머지는 색 + 마감."""
    color = _rgb(look["color"])
    if look["metal"]:
        return {**_metal(b, obj, look["metal"]), "color": color, "roughness": 0.28, "metalness": 1.0}, look["opacity"]
    if look["finish"] == "glass":
        return {"kind": "glass", "color": color, "ior": chiral_builders.SILICA_IOR, "roughness": 0.03}, 1.0
    roughness, metalness = PART_FINISH[look["finish"]]
    return {"kind": "solid", "color": color, "roughness": roughness, "metalness": metalness}, look["opacity"]


def _chiral(b: Builder, obj: dict) -> None:
    """카이랄 구조: 화면과 같은 함수(app.chiral.builders)로 만든 모양.

    주 부분: 금속이면 측정 굴절률(n, k)로 물리 도체 재질(optics.conductor), 아니면 물체 재질.
    실리카 껍질: 유리(굴절률 1.45). 나머지는 역할 색 · 불투명도.
    """
    raw = obj["shape"]["chiral"]
    if b.detail and raw.get("model") == "helicoid":
        raw = {**raw, "resolution": max(int(raw.get("resolution", 80)), FINAL_HELICOID_RESOLUTION)}  # 4K 가까이서 면 계단이 안 보이게
    if b.detail and raw.get("model") == "composed":
        raw = {**raw, "resolution": max(int(raw.get("resolution", 96)), FINAL_COMPOSED_RESOLUTION)}
    structure = ChiralBuild.model_validate({"structure": raw}).structure
    built = chiral_builders.build(structure)
    metal = getattr(structure, "material", None)
    for role, verts, faces in built.parts:
        spec = built.look(role)
        opacity = spec["opacity"]
        if role.startswith("part:"):
            material, opacity = _part_material(b, obj, spec)
        elif role == "main" and metal in optics.FILES:
            material = _metal(b, obj, metal)
        elif role == "glass":
            material = {"kind": "glass", "color": _rgb(spec["color"]), "ior": chiral_builders.SILICA_IOR, "roughness": 0.03}
            opacity = 1.0
        elif spec["color"] is None:
            material = _solid(obj)
        else:
            material = {"kind": "solid", "color": _rgb(spec["color"]), "roughness": 0.5, "metalness": 0.0}
        b.add(obj["id"], None, (verts, faces, np.zeros(len(verts), np.int64)), [0.0, 0.0, 0.0], material,
              extra={"opacity_scale": opacity, "role": role})


def _shape(b: Builder, obj: dict) -> None:
    """기본 도형."""
    shape = obj["shape"]
    kind = shape["kind"]
    if kind == "chiral":
        _chiral(b, obj)
        return
    mesh = (
        geometry.helix(shape["helix"]) if kind == "helix"
        else geometry.drawn_tube(shape["tube"]) if kind == "tube"
        else geometry.box(shape["size"]) if kind == "box"
        else geometry.plane(shape["size"]) if kind == "plane"
        else geometry.ellipsoid(shape["size"])
    )
    measured = obj["material"].get("measured_metal")
    b.add(obj["id"], None, mesh, [0.0, 0.0, 0.0], _metal(b, obj, measured) if measured else _solid(obj))


def _camera_scale(camera: dict, height: int) -> float:
    """첫 프레임에서 화면 1픽셀이 장면에서 몇 단위인지(카메라 → 목표 거리 기준)."""
    distance = math.dist(camera["position"], camera["target"]) or 1.0
    return 2 * distance * math.tan(math.radians(camera["fov"]) / 2) / height


def build(plan: dict, out: Path, settings: dict, triangle_limit: int, progress=None) -> dict:
    """꾸러미를 쓰고 보고서를 돌려준다."""
    scene = plan["scene"]
    anim = scene["animation"]
    width, height = resolution(settings)
    fps = settings.get("fps") or anim["fps"]
    if settings["still"]:
        times = [float(settings["time"])]
    else:
        start = float(settings.get("start") or 0.0)
        if start >= anim["duration"]:
            raise DataError("render_start_beyond_end")
        length = min(settings.get("duration") or anim["duration"] - start, anim["duration"] - start)
        times = [round(start + t, 6) for t in timeline.frame_times(length, fps)]
    first_camera = timeline.camera_at(anim, times[0], scene.get("camera"))
    if first_camera is None:
        raise DataError("render_needs_camera")
    pixel = _camera_scale(first_camera, height)
    radii = {"point": pixel, "line": pixel}
    b = Builder(out, triangle_limit)
    b.detail = settings.get("profile") == "final"
    objects = {o["id"]: o for o in scene["objects"]}
    steps: dict[str, int] = {}
    ranges: dict[str, dict[int, tuple[float, float]]] = {}

    for index, obj in enumerate(scene["objects"]):
        if progress:
            progress(index / max(1, len(scene["objects"])))
        kind = obj["type"]
        if kind == "geometry":
            _shape(b, obj)
        elif kind == "dataset":
            binding = obj["data"]
            if binding.get("series_id"):
                series = plan["series"].get(binding["series_id"])
                if not series:
                    b.warn("render_object_skipped", name=obj["name"])
                    continue
                steps[obj["id"]] = len(series["dataset_ids"])
                for k, dataset_id in enumerate(series["dataset_ids"]):
                    info = plan["datasets"].get(dataset_id)
                    if not info or not info.get("display"):
                        b.warn("render_object_skipped", name=obj["name"])
                        continue
                    _dataset_display(b, obj, k, info, series["stats"], radii, ranges)
                continue
            info = plan["datasets"].get(binding["dataset_id"])
            if not info or not info.get("display"):
                b.warn("render_object_skipped", name=obj["name"])
                continue
            time_steps = info["display"].get("time_steps")
            if time_steps:
                steps[obj["id"]] = len(time_steps["values"])
                with _load(Path(info["path"])) as data:
                    for k in range(len(time_steps["values"])):
                        rows = np.nonzero(np.asarray(data["steps"]) == k)[0]
                        variable = resolve(binding, info["meta"], info["display"])
                        rng = _data_piece(b, obj, k, info["display"], data, variable, rows, radii, "points")
                        if rng:
                            ranges.setdefault(obj["id"], {})[k] = rng
                            b.legend(obj, variable, info["meta"], rng)
            else:
                _dataset_display(b, obj, None, info, None, radii, ranges)
        elif kind == "analysis":
            info = plan["derivations"].get(obj["id"])
            if not info:
                b.warn("render_analysis_not_ready", name=obj["name"])
                continue
            display = info["display"]
            if display["kind"] == "volume":
                b.warn("render_volume_skipped", name=obj["name"])
                continue
            if display["kind"] == "empty":
                continue
            variable = resolve(obj["data"], info.get("meta"), display, derived=True)
            with _load(Path(info["path"])) as data:
                rng = _data_piece(b, obj, None, display, data, variable, None, radii, display["kind"])
            if rng:
                ranges.setdefault(obj["id"], {})[0] = rng
                b.legend(obj, variable, info.get("meta"), rng)

    particle_files = _particles(b, plan, anim, times, pixel)
    if scene["section"]["enabled"]:
        b.warn("render_section_ignored")

    frames = [_frame(scene, anim, t, objects, steps, ranges) for t in times]
    caption_list = ([c for c in anim.get("captions", []) if c.get("visible", True)]
                    if settings.get("captions", True) and anim.get("captions_on", True) else [])  # 끈 자막은 빼고
    preview_mark = settings.get("profile") == "preview" and settings.get("purpose") != "ai_reference"
    for f in frames:
        f["captions"] = captions.active(caption_list, f["time"])
        if preview_mark:
            f["captions"].append({"title": "PREVIEW", "subtitle": "denoised, not for publication", "place": "upper_right", "alpha": 0.55})
    look = settings.get("look", "scientific")
    if look in ("cinematic", "studio", *DOC_LOOKS) and any(p["material"]["kind"] == "map" for p in b.pieces):
        raise DataError("render_look_data_colors")  # AgX 가 색 지도 색을 바꾸므로(bright 는 Standard 라 괜찮음)
    effects = dict(anim.get("effects") or {})
    for f in frames:
        f["overlay"] = _overlay(f, anim, effects, height)
        if look in LIGHT_LOOKS:
            f["overlay"]["ink"] = "dark"  # 밝은 배경에는 어두운 글자 · 막대
    bounds = _scene_bounds(b.local_bounds, [f["objects"] for f in frames])
    package = {
        "version": 1,
        "settings": {**settings, "width": width, "height": height, "fps": fps, "frames": len(times)},
        "up": [0.0, 1.0, 0.0] if scene["view"]["up_axis"] == "y" else [0.0, 0.0, 1.0],
        "background": _rgb(scene["view"]["background"]),
        "lights": _lights(scene, objects),
        "objects": [{"id": o["id"], "parent": o["parent_id"], "type": o["type"]} for o in scene["objects"]],
        "pieces": b.pieces,
        "particles": particle_files,
        "frames": frames,
        "bounds": bounds,
        "effects": effects,
        "duration": anim["duration"],
        "cost": settings.get("cost"),  # 최종 GPU 꾸러미: 승인된 비용 작업(번호 · GPU · 시간당 단가)
    }
    (out / "package.json").write_text(json.dumps(package), encoding="utf-8")
    if progress:
        progress(1.0)
    return {
        "frames": len(times),
        "frame_offset": round(times[0] * fps) if not settings["still"] else None,  # 전체 영상에서 첫 프레임 번호(부분 렌더 합치기)
        "width": width,
        "height": height,
        "fps": fps,
        "pieces": len(b.pieces),
        "triangles": b.triangles,
        "pixel_size": pixel,
        "projection": settings.get("projection", "perspective"),
        "camera": first_camera,
        "colorbars": list(b.legends.values()),
        "length_unit": _length_unit(plan, scene),
        "warnings": b.warnings,
        "materials": list(b.materials.values()),
        "captions": {"count": len(caption_list), "font": captions.font_report()} if caption_list else None,
        "look": {"name": look, "decorative": [d for d in LOOK_DECOR.get(look, []) if not (d == "glossy floor" and effects.get("floor") is False)] + _effect_decor(effects),
                 "view_transform": "AgX" if look in ("cinematic", "studio", *DOC_LOOKS) else "Standard"},
    }


FINAL_HELICOID_RESOLUTION = 160  # 격자 160 칸 ≈ 1.8 nm(한 변 190 nm + 껍질), 4K 가까이서도 계단이 안 보임
FINAL_COMPOSED_RESOLUTION = 180

def _overlay(frame: dict, anim: dict, effects: dict, height: int) -> dict:
    """렌더 뒤에 얹을 것: 장면 전환 어둡기(0~1), 축척 막대용 '1 nm 당 픽셀'(초점 거리 = 카메라→목표 거리에서 잼)."""
    out: dict = {"fade": 0.0, "px_per_nm": None}
    if effects.get("fade_cuts"):
        half = float(effects.get("fade_seconds", 0.5))
        t = frame["time"]
        for cut in anim.get("cuts", []):
            gap = abs(t - cut)
            if gap < half:
                out["fade"] = max(out["fade"], 1.0 - gap / half)
    cam = frame.get("camera")
    if effects.get("scale_bar") and cam:
        distance = math.dist(cam["position"], cam["target"]) or 1.0
        out["px_per_nm"] = height / (2 * distance * math.tan(math.radians(cam["fov"]) / 2))
    return out


def _effect_decor(effects: dict) -> list[str]:
    names = {"fade_cuts": "fade to black at shot changes", "dust": "floating light particles", "light_sweep": "moving key light"}
    return [label for key, label in names.items() if effects.get(key)]


CINEMATIC_DECOR = ["background gradient", "glossy floor", "out-of-focus light dots", "haze (mist pass)", "bloom", "vignette",
                   "depth of field"]
DOC_LOOKS = ("doc_ink", "doc_slate", "doc_ember", "doc_moon")
LIGHT_LOOKS = ("bright",)  # 밝은 배경: 어두운 글자 · 막대
LOOK_DECOR = {"cinematic": CINEMATIC_DECOR, "studio": ["background gradient", "studio reflections", "vignette"], "bright": ["background gradient"],
              **{name: ["background gradient", "studio reflections", "shallow depth of field"] for name in DOC_LOOKS}}


def _scene_bounds(local: dict[str, list[np.ndarray]], frames: list[dict]) -> dict | None:
    """모든 프레임에서 보이는 물체 위치 · 크기를 합친 장면 범위(가운데 · 반지름). 조명 · 바닥 높이에 쓴다(회전은 반지름으로 덮음).

    과정 애니메이션처럼 나중에 나타나는 물체도 조명 · 바닥 안에 들어오게 첫 프레임만 보지 않는다. 같은 자리는 한 번만 센다.
    """
    seen = set()
    centers, radii = [], []
    for states in frames:
        for object_id, (lo, hi) in local.items():
            state = states.get(object_id)
            if state is None or not state.get("visible", True) or state.get("opacity", 1.0) <= 0:
                continue
            key = (object_id, *np.round(state["position"], 3), *np.round(state["scale"], 3))
            if key in seen:
                continue
            seen.add(key)
            scale = np.abs(np.asarray(state["scale"], np.float64))
            centers.append(np.asarray(state["position"], np.float64) + (lo + hi) / 2 * scale)
            radii.append(float(np.linalg.norm((hi - lo) / 2 * scale)))
    if not centers:
        return None
    centers = np.asarray(centers)
    lo = (centers - np.asarray(radii)[:, None]).min(axis=0)
    hi = (centers + np.asarray(radii)[:, None]).max(axis=0)
    return {"center": ((lo + hi) / 2).tolist(), "radius": float(np.linalg.norm(hi - lo) / 2), "min": lo.tolist(), "max": hi.tolist()}


def _dataset_display(b: Builder, obj: dict, step: int | None, info: dict, series_stats: dict | None, radii: dict, ranges: dict) -> None:
    """데이터셋 표시 하나(분자 · 메시 · 점)."""
    display = info["display"]
    if display["kind"] == "molecule":
        with _load(Path(info["path"])) as data:
            _molecule(b, obj, display, data)
        return
    if display["kind"] not in ("mesh", "points"):
        b.warn("render_bbox_skipped", name=obj["name"])
        return
    variable = resolve(obj["data"], info["meta"], display, series_stats)
    with _load(Path(info["path"])) as data:
        rng = _data_piece(b, obj, step, display, data, variable, None, radii, display["kind"])
    if rng:
        ranges.setdefault(obj["id"], {})[step or 0] = rng
        b.legend(obj, variable, info["meta"], rng)


def _particles(b: Builder, plan: dict, anim: dict, times: list[float], pixel: float) -> list[dict]:
    """입자: 프레임마다 위치를 미리 계산해 둔다(Blender 는 꼭짓점만 옮긴다)."""
    out = []
    for setting in anim.get("particles", []):
        info = plan["derivations"].get(setting["object_id"])
        if not info or info["display"]["kind"] != "lines":
            b.warn("render_particles_skipped", object_id=setting["object_id"])
            continue
        tau_var = next((v for v in info["display"]["variables"] if v["name"] == "IntegrationTime"), None)
        if tau_var is None:
            b.warn("render_particles_skipped", object_id=setting["object_id"])
            continue
        with _load(Path(info["path"])) as data:
            points = np.asarray(data["positions"], np.float64)
            tau = np.asarray(data[f"v{tau_var['index']}"], np.float64)[:, 0]
            segments = np.asarray(data["segments"])
            frames = np.stack([particles.positions_at(points, tau, segments, setting["per_line"], t * setting["time_scale"]) for t in times])
        if frames.shape[1] == 0:
            continue
        template, faces = geometry.icosphere(1)
        name = f"particles_{len(out):02d}.npz"
        np.savez(b.out / name, frames=frames.astype(np.float32), template=(template * PARTICLE_PIXELS * setting["size"] * pixel).astype(np.float32), faces=faces.astype(np.int32))
        out.append({"file": name, "object": setting["object_id"], "origin": info["display"].get("origin") or [0.0, 0.0, 0.0], "count": int(frames.shape[1]), "color": [1.0, 1.0, 1.0]})
    return out


def _effective_visible(states: dict, objects: dict, object_id: str) -> bool:
    """자기와 위 그룹이 모두 보여야 보인다."""
    current = objects.get(object_id)
    while current is not None:
        if not states[current["id"]]["visible"]:
            return False
        current = objects.get(current["parent_id"]) if current["parent_id"] else None
    return True


def _frame(scene: dict, anim: dict, t: float, objects: dict, steps: dict, ranges: dict) -> dict:
    """시각 t 의 카메라 · 물체 상태."""
    mode = anim.get("interpolation", "smooth")
    tracks = {tr["object_id"]: tr for tr in anim.get("tracks", [])}
    states = {}
    for obj in scene["objects"]:
        state = timeline.object_at(tracks.get(obj["id"]), obj, t, mode)
        state["grow"] = timeline.grow_at(tracks.get(obj["id"]), t, mode)
        if obj.get("data"):
            count = steps.get(obj["id"], 1)
            step = timeline.data_step(anim["data_time"], t, count, obj["data"].get("time_index", 0))
            state["step"] = step
            keyed = timeline.range_at(tracks.get(obj["id"]), t, mode)
            state["range"] = list(keyed) if keyed else list(ranges.get(obj["id"], {}).get(step, ranges.get(obj["id"], {}).get(0, (0.0, 1.0))))
        states[obj["id"]] = state
    for obj_id in states:
        states[obj_id]["visible"] = _effective_visible(states, objects, obj_id)
    return {"time": t, "camera": timeline.camera_at(anim, t, scene.get("camera")), "objects": states}


def _lights(scene: dict, objects: dict) -> dict:
    """장면 조명(없으면 화면 기본 조명과 같은 방향 · 세기)."""
    lights = [o for o in scene["objects"] if o["type"] == "light" and o.get("visible", True)]
    if not lights:
        return {"ambient": {"color": _rgb(DEFAULT_AMBIENT["sky"]), "ground": _rgb(DEFAULT_AMBIENT["ground"]), "intensity": DEFAULT_AMBIENT["intensity"]},
                "suns": [{"direction": DEFAULT_SUN["direction"], "color": _rgb(DEFAULT_SUN["color"]), "intensity": DEFAULT_SUN["intensity"]}], "default": True}
    ambient = [o for o in lights if o["light"]["kind"] == "ambient"]
    suns = []
    for o in lights:
        if o["light"]["kind"] != "directional":
            continue
        position = np.asarray(o["transform"]["position"], np.float64)
        direction = -position if np.linalg.norm(position) > 0 else np.array([0.0, -1.0, 0.0])
        suns.append({"direction": direction.tolist(), "color": _rgb(o["light"]["color"]), "intensity": o["light"]["intensity"]})
    amb = ambient[0]["light"] if ambient else None
    return {
        "ambient": {"color": _rgb(amb["color"]), "ground": _rgb(amb["color"]), "intensity": amb["intensity"]} if amb else None,
        "suns": suns,
        "default": False,
    }


def _length_unit(plan: dict, scene: dict) -> str | None:
    """장면의 데이터 좌표 단위가 하나로 같으면 그 단위(축척 막대에 씀), 아니면 None. 카이랄 구조는 nm."""
    units = set()
    for obj in scene["objects"]:
        if (obj.get("shape") or {}).get("kind") == "chiral":
            units.add("nm")
        binding = obj.get("data")
        if not binding:
            continue
        info = plan["datasets"].get(binding["dataset_id"])
        coords = ((info or {}).get("meta") or {}).get("coordinates") or {}
        units.add(coords.get("length_unit"))
    return units.pop() if len(units) == 1 else None
