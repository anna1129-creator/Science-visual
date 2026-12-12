"""줄거리 → 장면(물체 · 키 · 자라나기 · 자막 · 카메라). 같은 줄거리는 늘 같은 장면이 된다(무작위 없음).

정해진 동작만 만든다:
- intro: 주인공을 보여 줌
- coat: 둥근 껍질(실리카, 굴절률 1.45)이 나타남. 안쪽 면은 입자 모양 그대로(core = hollow 주형)
- etch_to_seed: 안의 금속을 바깥부터 줄어드는 구와의 교집합으로 깎아 둥근 씨앗만 남김
- grow_fill: 씨앗에서 커지는 구와 최종 모양의 교집합 → 처음엔 둥글다가 주형을 채움
- remove_shell: 껍질이 사라짐
- compare_materials · compare_handedness: 같은 모양을 금속별 · 손잡이별로 나란히
- grow_stages: 단계마다 모양이 바뀜(나노결정 구 · 팔면체 등 → 주인공). 단계마다 카메라가 그 크기에 맞춰 다시 담는다(축척 막대가 실제 크기)
- size_series: 같은 모양을 크기만 바꿔 실제 비율로 나란히(바닥을 맞춤)
- compare_variants: 조건이 다른 결과(손잡이 · 금속 · 크기)를 나란히
- note: 자막만
- add_parts · remove_parts · show_parts · vary: 조립 구조(composed)의 부품이 나타남 · 사라짐 · 값 하나를 바꾼 모양들
세 일반 장면(grow_stages · size_series · compare_variants)은 어느 논문이든 쓸 수 있게 만든 것이다(2026-12-08 사용자: 논문마다 따로 추가하지 말 것).
시간 · 카메라는 모식도다(줄거리 note 를 마지막 자막에 넣는다).
"""

from __future__ import annotations

import math

import numpy as np

from app.chiral import builders as chiral_builders
from app.chiral import optics
from app.chiral.router import BuildIn as ChiralBuild
from app.composed import variants as composed_variants
from app.storyboard.schema import SHELL_SHOTS, Storyboard, palette_of

FPS = 24
FOV = 30.0
ASPECT = 16 / 9
MARGIN = 1.3          # 담을 반지름에 곱하는 여유(자막 자리)
CORE = 0.99           # 주형 안쪽 면과 겹쳐 그려지지 않게 금속은 1 % 작게
MOULD_SEE = 0.4       # 녹이기 · 채우기 동안 주형 불투명도(속이 보이게)
DEFAULT_SHELL = 40.0  # 줄거리에 두께가 없을 때(nm)
DEFAULT_SEED = 0.12   # 씨앗 반지름 = 입자 반지름 × 0.12 (줄거리에 없을 때)
GLASS = {"base_color": "#eef6ff", "roughness": 0.05, "metalness": 0.0}
DETAIL = {"helicoid": {"resolution": 110}}


class StoryboardError(ValueError):
    """만들 수 없는 줄거리. code 는 화면 번역 코드, params 는 값."""

    def __init__(self, code: str, **params):
        super().__init__(code)
        self.code, self.params = code, params


def metal_look(metal: str) -> dict:
    """측정 반사율 색(화면용). 렌더는 측정 n, k 를 쓴다."""
    return {"base_color": optics.conductor(metal)["srgb"], "roughness": 0.28, "metalness": 1.0}


def structure_for(sb: Storyboard, warnings: list[dict], **override) -> dict:
    """주인공 구조(모형 기본값 + 줄거리 값). 모형에 없는 이름은 무시하고 알린다."""
    if sb.subject.model == "composed":
        try:
            return composed_variants.changed(sb.subject.composed, sb.subject.handedness, among=composed_variants.final_parts(sb), **{k: v for k, v in override.items() if not k.startswith("_")})
        except ValueError as exc:
            raise StoryboardError("storyboard_bad_structure", message=str(exc)[:300]) from exc
    base = {"model": sb.subject.model, "material": sb.subject.material, "handedness": sb.subject.handedness, **DETAIL.get(sb.subject.model, {})}
    probe = ChiralBuild.model_validate({"structure": {"model": sb.subject.model}}).structure
    fields = set(type(probe).model_fields)
    for p in sb.subject.params:
        if p.name in fields and p.name not in ("model", "material", "handedness"):
            base[p.name] = p.value
        elif not override.get("_quiet"):
            warnings.append({"code": "storyboard_param_ignored", "params": {"name": p.name}})
    base.update({k: v for k, v in override.items() if not k.startswith("_")})
    try:
        return ChiralBuild.model_validate({"structure": base}).structure.model_dump()
    except ValueError as exc:
        raise StoryboardError("storyboard_bad_structure", message=str(exc)[:300]) from exc


SOURCE_KIND = {"stated_in_text": "paper", "measured_from_figure": "estimate", "assumed": "user"}


def sources_for(sb: Storyboard, structure: dict) -> dict:
    """줄거리 값의 출처(쪽 · 인용 · 근거 종류)를 장면의 구조 값마다 붙인다. 값이 줄거리와 같은 칸만(비교 장면에서 바꾼 금속 등은 뺌)."""
    out = {}
    for p in sb.subject.params:
        if p.name in structure and structure[p.name] == p.value:
            out[p.name] = {"kind": SOURCE_KIND[p.basis], "value": p.value, "label": (sb.reference or sb.title)[:300],
                           "page": p.page, "quote": p.quote or None, "note": None}
    return out


def radius_of(structure: dict) -> float:
    """만든 모양을 덮는 구의 반지름(원점 기준)."""
    coarse = {**structure, "resolution": 48} if structure.get("model") in ("helicoid", "composed") else structure  # 크기만 재므로 거칠게
    built = chiral_builders.build(ChiralBuild.model_validate({"structure": coarse}).structure)
    if not built.parts:
        raise StoryboardError("storyboard_bad_structure", message="; ".join(str(i["params"]) for i in built.issues)[:300])
    pts = np.concatenate([p[1] for p in built.parts])
    return float(np.linalg.norm(pts, axis=1).max())


def subject_name(sb: Storyboard, metal: str | None = None) -> str:
    """물체 이름."""
    if sb.subject.model == "composed":
        return (sb.subject.composed.name or "Structure")[:80]
    return f"{metal or sb.subject.material} {sb.subject.model}"


def subject_size(structure: dict) -> float:
    """주인공의 '크기'(nm, 가로 폭): 헬리코이드 = 모서리, 그 밖 = 덮는 구의 지름. size_series · 단계 크기의 기준."""
    return float(structure["edge"]) if structure.get("model") == "helicoid" else 2 * radius_of(structure)


def crystal(shape: str, size: float, metal: str) -> dict:
    """나노결정 구조(모서리는 크기의 6 % 로 둥글게)."""
    return ChiralBuild.model_validate({"structure": {"model": "nanocrystal", "shape": shape, "size": size, "material": metal,
                                                     "corner_radius": round(size * 0.06, 3)}}).structure.model_dump()


def check_order(sb: Storyboard) -> None:
    """동작 순서 · 지원 확인."""
    seen = set()
    for i, shot in enumerate(sb.shots):
        if shot.kind in SHELL_SHOTS and sb.subject.model != "helicoid":
            raise StoryboardError("storyboard_shot_unsupported", index=i + 1, kind=shot.kind, model=sb.subject.model)
        if shot.kind in (*composed_variants.PART_SHOTS, "vary") and sb.subject.model != "composed":
            raise StoryboardError("storyboard_shot_unsupported", index=i + 1, kind=shot.kind, model=sb.subject.model)
        if shot.kind in composed_variants.PART_SHOTS and not set(shot.parts) & {p.id for p in sb.subject.composed.parts}:
            raise StoryboardError("storyboard_shot_needs_parts", index=i + 1)
        if shot.kind == "vary" and (len(shot.vary_values) < 2 or shot.vary_name not in sb.subject.composed.scope()):
            raise StoryboardError("storyboard_shot_needs_values", index=i + 1)
        need = {"etch_to_seed": "coat", "grow_fill": "etch_to_seed", "remove_shell": "coat"}.get(shot.kind)
        if need and need not in seen:
            raise StoryboardError("storyboard_shot_order", index=i + 1, kind=shot.kind, needs=need)
        if shot.kind == "grow_fill" and shot.metal is None:
            raise StoryboardError("storyboard_shot_needs_metal", index=i + 1)
        if shot.kind == "compare_materials" and len(shot.metals) < 2:
            raise StoryboardError("storyboard_shot_needs_metals", index=i + 1)
        if shot.kind == "grow_stages" and len(shot.stages) < 2:
            raise StoryboardError("storyboard_shot_needs_stages", index=i + 1)
        if shot.kind == "size_series" and len(shot.sizes) < 2:
            raise StoryboardError("storyboard_shot_needs_sizes", index=i + 1)
        if shot.kind == "compare_variants" and len(shot.variants) < 2:
            raise StoryboardError("storyboard_shot_needs_variants", index=i + 1)
        if shot.kind == "remove_shell" and "remove_shell" in seen:
            raise StoryboardError("storyboard_shot_order", index=i + 1, kind=shot.kind, needs="coat")
        seen.add(shot.kind)


class Track:
    """물체 하나의 키(시각마다 전체 상태). 앞 상태를 이어받아 바꾼 칸만 적는다."""

    def __init__(self, position=(0.0, 0.0, 0.0), visible=False, opacity=0.0, scale=1.0):
        self.state = {"position": list(position), "visible": visible, "opacity": opacity, "scale": scale}
        self.keys: dict[float, dict] = {0.0: dict(self.state)}
        self.grow: dict[float, float] = {}

    def at(self, t: float, **change) -> None:
        t = round(max(0.0, t), 3)
        later = [k for k in self.keys if k > t]
        if later:  # 시간 순서로만 쓴다
            raise ValueError("keys must be added in time order")
        self.state.update(change)
        self.keys[t] = dict(self.state)

    def show(self, t0: float, t1: float, opacity: float = 1.0) -> None:
        self.at(t0, visible=True, opacity=self.state["opacity"] if self.state["visible"] else 0.0)
        self.at(t1, visible=True, opacity=opacity)

    def hide(self, t0: float, t1: float) -> None:
        self.at(t0)
        self.at(t1, opacity=0.0)
        self.at(t1 + 0.04, visible=False)

    def dump(self, object_id: str, rotation: list[float]) -> dict:
        keys = [{"time": t, "position": s["position"], "rotation": rotation, "scale": [s["scale"]] * 3, "opacity": round(s["opacity"], 4),
                 "visible": s["visible"]} for t, s in sorted(self.keys.items())]
        grow = [{"time": t, "radius": r} for t, r in sorted(self.grow.items())]
        return {"object_id": object_id, "transform": keys, "color_range": [], "grow": grow}


DOC_BACKGROUND = {"doc_ink": "#0d0e10", "doc_slate": "#0a1018", "doc_ember": "#120b07", "doc_moon": "#050506"}  # 편집 화면 바탕(렌더 배경의 가운데 색)
STYLE_LOOK = {
    "structure": ("studio", {"scale_bar": True}),
    "scientific": ("bright", {"scale_bar": True}),
    "cinematic": ("cinematic", {"fade_cuts": True, "fade_seconds": 0.45, "dust": True, "dust_count": 140, "light_sweep": True, "sweep_degrees": 50.0}),
}


def _key(time: float, dist: float, angle_deg: float, elevation: float, cx: float, radius: float) -> dict:
    a = math.radians(angle_deg)
    return {"time": round(time, 3), "position": [cx + dist * math.cos(elevation) * math.sin(a), dist * math.sin(elevation),
                                                 dist * math.cos(elevation) * math.cos(a)],
            "target": [cx, -0.18 * radius, 0.0], "fov": FOV}


def camera_keys(style: str, plan: list[tuple[float, float, float]], shots: list[float], duration: float,
                fronts: frozenset[int] = frozenset()) -> list[dict]:
    """방향별 카메라. plan = (장면 시작 시각, 담을 반지름, 가운데 x) 목록(마지막은 끝).
    fronts = 정면에서 볼 구간 번호(나란히 놓은 장면: 비스듬히 보면 뒤쪽이 원근 때문에 작아 보여 크기 비교가 틀어짐).

    structure: 영상 동안 한 바퀴(1 초마다 키 → 곡선 보간으로 고른 원 운동), 높이 일정.
    scientific: 장면마다 고정 시점(3/4 앞), 장면 안에서 7 % 천천히 다가감, 장면 사이는 바로 바뀜(컷).
    cinematic: 높고 먼 곳에서 내려오며 시작(크레인) → 궤도 → 끝에 물러나며 올라감.
    """
    tan = math.tan(math.radians(FOV / 2))

    def radius_at(t: float) -> tuple[float, float]:
        current = plan[0]
        for item in plan:
            if item[0] <= t + 1e-9:
                current = item
        return current[1], current[2]

    keys: list[dict] = []
    if style == "structure":
        steps = max(4, int(math.ceil(duration)))
        for i in range(steps + 1):
            t = duration * i / steps
            r, cx = radius_at(t)
            keys.append(_key(t, r * MARGIN / tan, -60 + 360 * t / duration, 0.32, cx, r))
    elif style == "scientific":
        start = 0.0
        for k, length in enumerate(shots):
            r, cx = radius_at(start)
            dist = r * MARGIN / tan
            angle, elev = (0.0, 0.1) if k in fronts else (30.0 if k % 2 == 0 else -25.0, 0.22)
            keys.append(_key(start, dist, angle, elev, cx, r))
            keys.append(_key(start + length - 0.04, dist * 0.93, angle, elev, cx, r))
            start += length
    else:
        for k, (t, r, cx) in enumerate(plan):
            dist = r * MARGIN / tan
            angle = -40 + 60 * (t / duration if duration else 0)
            if k == 0:
                keys.append(_key(t, dist * 2.2, angle - 25, 0.95, cx, r))  # 높고 멀리서 내려오며 시작(크레인)
                first_end = min(shots[0] * 0.85, 3.0)  # 다음 장면 키와 겹치지 않게 첫 장면 안에서 끝냄
                keys.append(_key(first_end, dist, angle - 10, 0.25, cx, r))
            elif k == len(plan) - 1:
                keys.append(_key(t, dist * 1.35, angle + 8, 0.45, cx, r))  # 끝: 물러나며 올라감
            elif k - 1 in fronts:
                keys.append(_key(t, dist, 0.0, 0.12, cx, r))
            else:
                keys.append(_key(t, dist, angle, 0.25 + 0.06 * math.sin(k), cx, r))
    dedup: dict[float, dict] = {}
    for key in sorted(keys, key=lambda k: k["time"]):
        dedup[key["time"]] = key
    return list(dedup.values())


def build(sb: Storyboard) -> tuple[dict, list[dict]]:
    """줄거리 → (장면 dict, 알림 목록)."""
    check_order(sb)
    warnings: list[dict] = []
    subject = structure_for(sb, warnings)
    # 카메라는 영상 동안 한 번이라도 보이는 부품까지 담는다
    r0 = radius_of({**subject, "show": composed_variants.present_parts(sb)} if sb.subject.model == "composed" else subject)
    rotation = [15.0, 30.0, 0.0]
    objects: list[dict] = []
    tracks: dict[str, Track] = {}

    def add(oid: str, name: str, structure: dict, material: dict, position=(0.0, 0.0, 0.0), visible=False) -> Track:
        objects.append({"id": oid, "name": name, "type": "geometry", "visible": True, "opacity": 1.0,
                        "transform": {"position": list(position), "rotation": rotation, "scale": [1.0, 1.0, 1.0]},
                        "material": material, "shape": {"kind": "chiral", "chiral": structure, "sources": sources_for(sb, structure)}})
        tracks[oid] = Track(position, visible=visible, opacity=1.0 if visible else 0.0)
        return tracks[oid]

    has_shell = any(s.kind == "coat" for s in sb.shots)
    shell_t = next((s.amount for s in sb.shots if s.kind == "coat" and s.amount), None)
    shell_t = shell_t or next((p.value for p in sb.subject.params if p.name == "shell_thickness"), None) or DEFAULT_SHELL
    full = r0 * 1.04
    seed = next((s.amount for s in sb.shots if s.kind == "etch_to_seed" and s.amount), None) or r0 * DEFAULT_SEED

    pieces: dict[str, Track] = {}  # 조립 구조에서 따로 나타나거나 사라지는 부품
    moving: set[str] = set()
    if sb.subject.model == "composed":
        start, changes, _ = composed_variants.walk(sb)
        moving = composed_variants.moving_parts(sb)
        resting = [p.id for p in sb.subject.composed.parts if p.id in start and p.id not in moving]
        for part in sb.subject.composed.parts:
            if part.id in moving:
                pieces[part.id] = add(f"part_{part.id}", part.label or part.id, {**subject, "show": [part.id]}, metal_look(sb.subject.material),
                                      visible=part.id in start)
        subject = {**subject, "show": composed_variants.final_parts(sb)}
    core = add("subject", subject_name(sb), structure_for(sb, warnings, _quiet=True, shell_thickness=0, core="filled")
               if sb.subject.model == "helicoid" else {**subject, "show": resting} if moving and resting else subject, metal_look(sb.subject.material), visible=not moving or bool(resting))
    core.state["scale"] = CORE if has_shell else 1.0
    core.keys[0.0] = dict(core.state)
    mould = None
    r1 = r0
    if has_shell:
        mould_structure = structure_for(sb, warnings, _quiet=True, shell_thickness=shell_t, shell_shape="rounded", core="hollow")
        mould = add("shell", "Silica shell (mould)", mould_structure, dict(GLASS))
        r1 = radius_of(mould_structure)

    current = core          # 지금 보이는 '결과' 물체
    current_metal = sb.subject.material
    frame_r = r0            # 카메라가 담을 반지름
    fronts: set[int] = set()  # 정면에서 볼 구간(나란히 놓은 장면)
    segs: list[tuple[float, float, float]] = []  # 카메라 구간 (시작, 길이, 담을 반지름). 보통 장면 하나, grow_stages 는 단계마다
    captions: list[dict] = []
    base_size = subject_size(subject)
    filled = structure_for(sb, warnings, _quiet=True, shell_thickness=0, core="filled") if sb.subject.model == "helicoid" else subject

    def clear(at: float) -> None:
        """지금 보이는 물체를 모두 사라지게(다음 장면 준비)."""
        for track in tracks.values():
            if track.state["visible"] and max(track.keys) <= at:
                track.hide(at, at + 0.4)

    def structure_with(**change) -> dict:
        if sb.subject.model == "helicoid":
            return structure_for(sb, warnings, _quiet=True, shell_thickness=0, core="filled", **change)
        return structure_for(sb, warnings, _quiet=True, **change)
    t = 0.0
    fill_count = 0
    for i, shot in enumerate(sb.shots):
        s, e = t, t + shot.duration
        d = shot.duration
        if shot.kind == "coat":
            mould.show(s + 0.1 * d, s + 0.6 * d)
            frame_r = r1
        elif shot.kind == "etch_to_seed":
            mould.at(s)
            mould.at(min(e, s + 0.6), opacity=MOULD_SEE)
            core.grow[round(s, 3)] = full
            core.grow[round(e - 0.2 * d, 3)] = seed
        elif shot.kind == "grow_fill":
            fill_count += 1
            structure = structure_for(sb, warnings, _quiet=True, shell_thickness=0, core="filled", material=shot.metal)
            fill = add(f"fill{fill_count}", f"{shot.metal} grown in the mould", structure, metal_look(shot.metal))
            fill.state["scale"] = CORE
            fill.keys[0.0] = dict(fill.state)
            fill.show(s, s + 0.15)
            fill.grow[round(s, 3)] = seed
            fill.grow[round(e - 0.15 * d, 3)] = full
            if current is not core and current is not fill:
                current.hide(s, s + 0.3)
            current, current_metal = fill, shot.metal
        elif shot.kind == "remove_shell":
            mould.hide(s, s + 0.6 * d)
            if core is not current:
                core.at(s + 0.6 * d)
                core.at(s + 0.6 * d + 0.04, visible=False, opacity=0.0)
            current.at(s + 0.6 * d)
            current.at(e, scale=1.0)
            frame_r = r0
        elif shot.kind in composed_variants.PART_SHOTS:
            appear, vanish = changes[i]
            for part_id in vanish:
                pieces[part_id].hide(s + 0.05 * d, s + 0.4 * d)
            order = [p for p in shot.parts if p in appear]  # 적힌 차례대로 하나씩
            each = 0.75 * d / max(1, len(order))
            for k, part_id in enumerate(order):
                a = s + 0.1 * d + k * each
                pieces[part_id].show(a, a + 0.8 * each)
        elif shot.kind in ("compare_materials", "compare_handedness"):
            variants = ([{"material": m} for m in shot.metals] if shot.kind == "compare_materials"
                        else [{"handedness": "right", "material": current_metal}, {"handedness": "left", "material": current_metal}])
            gap = 2.3 * r0
            xs = [(k - (len(variants) - 1) / 2) * gap for k in range(len(variants))]
            clear(s)
            for k, (variant, x) in enumerate(zip(variants, xs)):
                metal = variant["material"]
                structure = structure_for(sb, warnings, _quiet=True, shell_thickness=0, core="filled", **variant) if sb.subject.model == "helicoid" \
                    else structure_for(sb, warnings, _quiet=True, **variant)
                label = metal if shot.kind == "compare_materials" else f"{variant['handedness']}-handed {metal}"
                cmp = add(f"cmp{i + 1}_{k + 1}", label, structure, metal_look(metal), position=(x, 0.0, 0.0))
                cmp.show(s + 0.3, s + 1.2)
            frame_r = (abs(xs[0]) + r0) / ASPECT  # 나란히 놓은 것은 가로로 담는다(16:9)
        elif shot.kind == "grow_stages":
            clear(s)
            seg = d / len(shot.stages)
            prev_size = None
            for k, stage in enumerate(shot.stages):
                a, b = s + k * seg, s + (k + 1) * seg
                if stage.shape == "final":
                    size = stage.size or base_size
                    obj = add(f"stage{i + 1}_{k + 1}", f"{subject_name(sb, current_metal)} ({size:g} nm)", filled, metal_look(current_metal))
                    scale, radius = size / base_size, r0 * size / base_size
                else:
                    size = stage.size or (prev_size * 1.8 if prev_size else base_size * 0.3)
                    structure = crystal(stage.shape, size, current_metal)
                    obj = add(f"stage{i + 1}_{k + 1}", f"{current_metal} {stage.shape.replace('_', ' ')} ({size:g} nm)", structure,
                              metal_look(current_metal))
                    scale, radius = 1.0, radius_of(structure)
                obj.state["scale"] = scale * 0.9  # 단계 안에서 조금 자라 보이게(0.9 → 1)
                obj.keys[0.0] = dict(obj.state)
                obj.show(a, a + min(0.4, seg / 3))
                obj.at(b - min(0.4, seg / 3), scale=scale)
                if k < len(shot.stages) - 1:
                    obj.hide(b - 0.05, b + 0.35)
                current = obj
                prev_size = size
                segs.append((a, seg, radius))
            t = e
            captions.append({"start": round(s, 3), "end": round(e, 3), "title": shot.title, "subtitle": shot.subtitle, "place": "lower_left"})
            continue
        elif shot.kind in ("size_series", "compare_variants", "vary"):
            clear(s)
            if shot.kind == "vary":
                value = next(v for v in sb.subject.composed.values if v.name == shot.vary_name)
                unit = {"nm": " nm", "deg": "°"}.get(value.unit, "")
                items = [{"size": base_size, "label": f"{value.label or value.name} {v:g}{unit}", "change": {"values": {value.name: v}}} for v in shot.vary_values]
            elif shot.kind == "size_series":
                items = [{"size": v, "label": f"{v:g} nm", "change": {}} for v in shot.sizes]
            else:
                items = [{"size": v.size or base_size, "label": v.label,
                          "change": {k: val for k, val in (("handedness", v.handedness), ("material", v.material)) if val}} for v in shot.variants]
            radii = [radius_of(structure_with(**it["change"])) if shot.kind == "vary" else r0 * it["size"] / base_size for it in items]
            gap = 0.35 * max(radii)
            widths = [2 * r for r in radii]
            total = sum(widths) + gap * (len(items) - 1)
            x = -total / 2
            top = max(radii)
            for k, (it, r) in enumerate(zip(items, radii)):
                metal = it["change"].get("material", current_metal)
                obj = add(f"{'size' if shot.kind == 'size_series' else 'vary' if shot.kind == 'vary' else 'var'}{i + 1}_{k + 1}", it["label"], structure_with(**it["change"]),
                          metal_look(metal), position=(x + r, -(top - r) * 0.85, 0.0))  # 바닥을 맞춤
                objects[-1]["visible"] = False  # 편집 화면에서 주인공과 겹치지 않게. 영상에서는 타임라인이 보이게 한다
                obj.state["scale"] = it["size"] / base_size
                obj.keys[0.0] = dict(obj.state)
                obj.show(s + 0.3 + 0.25 * k, s + 1.0 + 0.25 * k)
                current = obj
                x += 2 * r + gap
            frame_r = max(total / 2 / ASPECT, top) * 1.05
            fronts.add(len(segs))
        t = e
        segs.append((s, d, frame_r))
        captions.append({"start": round(s, 3), "end": round(e, 3), "title": shot.title, "subtitle": shot.subtitle, "place": "lower_left"})
    duration = round(t, 3)
    captions.insert(0, {"start": 0.0, "end": round(min(sb.shots[0].duration, 4.0), 3), "title": sb.title,
                        "subtitle": sb.reference, "place": "upper_left"})
    last = sb.shots[-1]
    note = sb.note.split(". ")[0].rstrip(".") + "." if len(sb.note) > 140 else sb.note  # 긴 메모는 첫 문장만(화면을 덮지 않게)
    captions.append({"start": round(duration - last.duration, 3), "end": duration, "title": "Schematic", "subtitle": note[:160], "place": "upper_left"})

    plan = [(0.0, segs[0][2], 0.0)] + [(a, r, 0.0) for a, _, r in segs] + [(duration, segs[-1][2], 0.0)]
    camera = camera_keys(sb.style, plan, [length for _, length, _ in segs], duration, frozenset(fronts))
    cuts = []
    acc = 0.0
    for shot in sb.shots[:-1]:
        acc += shot.duration
        cuts.append(round(acc, 3))
    look, effects = STYLE_LOOK[sb.style]
    if sb.style == "cinematic":  # 2026-12-08: 지식채널e 처럼 차분하게, 영상마다 다른 배경 — 먼지 · 빛 훑기 없이
        look, effects = palette_of(sb), {"fade_cuts": True, "fade_seconds": 0.6}

    scene = {
        "objects": objects,
        "view": {"grid": False, "axes": False, "up_axis": "y", "background": DOC_BACKGROUND.get(look, "#05080e" if sb.style != "scientific" else "#f4f6f9"), "look": look},
        "camera": {k: camera[0][k] for k in ("position", "target", "fov")},
        "animation": {"duration": duration, "fps": FPS, "interpolation": "spline", "camera": camera,
                      "tracks": [tracks[o["id"]].dump(o["id"], rotation) for o in objects], "captions": captions,
                      "effects": effects, "cuts": cuts},
    }
    unique = {w["params"].get("name"): w for w in warnings}
    return scene, list(unique.values())
