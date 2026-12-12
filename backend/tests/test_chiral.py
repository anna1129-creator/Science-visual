"""카이랄 구조: 모양 · 거울상 · 손잡이 판정 · 겹침 알림 · 원편광 관례 · API · 장면 · 렌더 꾸러미."""

import base64
import itertools
import json
import math
import re
from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

from app.chiral import builders as b
from app.chiral import schemas as s
from app.chiral.presets import PRESETS
from app.composed.examples import EXAMPLES
from app.projects.scene import Scene
from tests.helpers import make_project


def codes(built: b.Built, level: str | None = None) -> list[str]:
    return [i["code"] for i in built.issues if level is None or i["level"] == level]


def all_verts(built: b.Built) -> np.ndarray:
    return np.concatenate([p[1] for p in built.parts])


def cube_rotations() -> list[np.ndarray]:
    """정육면체 회전 24개(부호 있는 치환 행렬 중 행렬식 +1)."""
    out = []
    for perm in itertools.permutations(range(3)):
        for signs in itertools.product((1, -1), repeat=3):
            m = np.zeros((3, 3))
            for row, (col, sign) in enumerate(zip(perm, signs)):
                m[row, col] = sign
            if np.linalg.det(m) > 0:
                out.append(m)
    return out


def same_set(a: np.ndarray, bb: np.ndarray, tol: float) -> bool:
    """두 점 집합이 같은지(모든 점이 상대 집합 안에 tol 이내로 있는지)."""
    if len(a) != len(bb):
        return False
    for chunk in np.array_split(a, max(1, len(a) // 400)):
        d = np.sqrt(((chunk[:, None, :] - bb[None, :, :]) ** 2).sum(-1)).min(axis=1)
        if d.max() > tol:
            return False
    return True


# --- 모양 ---

def model_of(name: str, **hand):
    """모형 기본값. 조립 구조는 기본이 공이라 손잡이가 있는 견본으로."""
    if name == "composed":
        return s.MODELS[name].model_validate({**EXAMPLES["dna_origami"], **hand})
    return s.MODELS[name](**hand)


@pytest.mark.parametrize("name", list(s.MODELS))
def test_every_model_builds_both_hands(name):
    field = s.HAND_FIELD[name]
    for hand in s.HAND_VALUES[field]:
        built = b.build(model_of(name, **{field: hand}))
        assert built.parts and built.triangles() > 0
        for role, verts, faces in built.parts:
            assert built.look(role)
            assert np.isfinite(verts).all()
            assert faces.min() >= 0 and faces.max() < len(verts)
        assert not codes(built, "error")


@pytest.mark.parametrize("name", list(s.MODELS))
def test_left_is_exact_mirror_of_right(name):
    field = s.HAND_FIELD[name]
    right, left = (b.build(model_of(name, **{field: h})) for h in s.HAND_VALUES[field])
    axis = 1 if name == "cpl_beam" else 2
    mirrored = all_verts(right).copy()
    mirrored[:, axis] *= -1
    assert np.allclose(mirrored, all_verts(left))
    assert not np.allclose(all_verts(right), all_verts(left))


@pytest.mark.parametrize("name", ["particle_helix", "rod_stack", "helix_array", "ciss_device"])
def test_measured_handedness_matches_setting(name):
    model = s.MODELS[name]
    assert b.build(model(handedness="right")).measured_handedness == "right"
    assert b.build(model(handedness="left")).measured_handedness == "left"


def test_particle_helix_positions_follow_formula():
    c = s.ParticleHelix(count=9, turns=1, helix_radius=17, pitch=57, particle_diameter=10)
    built = b.build(c)
    centers = built.physics["spheres"]["centers"]
    assert np.allclose(np.hypot(centers[:, 0], centers[:, 2]), 17)
    assert np.allclose(np.diff(centers[:, 1]), 57 / 8)
    step = 2 * math.pi / 8
    expected = math.hypot(2 * 17 * math.sin(step / 2), 57 / 8)
    derived = {d["name"]: d["value"] for d in built.derived}
    assert derived["nearest_centre_distance"] == pytest.approx(expected, abs=1e-5)
    assert derived["nearest_gap"] == pytest.approx(expected - 10, abs=1e-5)
    assert derived["angle_step"] == pytest.approx(45)


def test_particle_overlap_and_flat_arrangement_are_reported():
    assert "chiral_particles_overlap" in codes(b.build(s.ParticleHelix(particle_diameter=20)), "error")
    flat = b.build(s.ParticleHelix(count=3, turns=1))  # 0°, 180°, 360° → 한 평면
    assert "chiral_flat_arrangement" in codes(flat)
    assert flat.measured_handedness is None
    inside = b.build(s.ParticleHelix(helix_radius=10, particle_diameter=6, pitch=80, scaffold_diameter=16))
    assert "chiral_particles_inside_scaffold" in codes(inside)


def _rotate_grid(values: np.ndarray, matrix: np.ndarray) -> np.ndarray:
    """원점 대칭 격자 위 값을 부호 있는 축 바꾸기 행렬로 돌린다: out[p] = values[M p]."""
    last = values.shape[0] - 1
    index = np.indices(values.shape)
    q = []
    for r in range(3):
        axis = int(np.nonzero(matrix[r])[0][0])
        q.append(index[axis] if matrix[r][axis] > 0 else last - index[axis])
    return values[q[0], q[1], q[2]]


def test_helicoid_is_chiral_only_with_twist():
    """모양 정의(격자 위 부호 거리)로 정확히 확인: 24 회전 모두에 대해 자기 자신과 같고(432),
    바람개비 비킴 · 휨 · 기울기 중 하나라도 있으면 거울상이 어떤 회전으로도 겹치지 않는다(카이랄). 모두 0 이면 겹친다."""
    rotations = cube_rotations()
    assert len(rotations) == 24
    cases = ((0.0, 0.0, 0.14, True), (60.0, 30.0, 0.0, True), (0.0, 30.0, 0.0, True), (60.0, 0.0, 0.0, True), (0.0, 0.0, 0.0, False))
    for twist, tilt, offset, chiral in cases:
        c = s.Helicoid(twist=twist, tilt=tilt, offset=offset, gap_width=20, gap_depth=30, edge=150)
        values, _ = b.helicoid_sdf(c, 40)
        tol = 1e-9 * c.edge
        assert all(np.allclose(_rotate_grid(values, r.astype(int)), values, atol=tol) for r in rotations)
        mirror = values[:, :, ::-1]
        matches = [np.allclose(_rotate_grid(mirror, r.astype(int)), values, atol=tol) for r in rotations]
        assert any(matches) is not chiral, (twist, tilt, offset)
    assert "chiral_no_twist" in codes(b.build(s.Helicoid(twist=0, tilt=0, offset=0, resolution=24)))
    assert "chiral_no_twist" not in codes(b.build(s.Helicoid(twist=0, tilt=0, resolution=24)))


def test_helicoid_gaps_cut_through_edges():
    """reach > 1 이면 틈이 모서리를 넘어 이웃 면까지 깎는다(논문 그림의 '모서리마다 기울어진 틈')."""
    a = 75.0
    inside_edge_point = np.array([[a - 8.0, 0.0, a - 8.0]])  # +X · +Z 모서리 안쪽(둥근 모서리보다 안)
    long_reach, _ = b.helicoid_sdf(s.Helicoid(reach=1.5, twist=0, tilt=0, gap_width=20, gap_depth=30), 60)
    short_reach, coords = b.helicoid_sdf(s.Helicoid(reach=0.6, twist=0, tilt=0, gap_width=20, gap_depth=30), 60)
    i = int(np.argmin(np.abs(coords - inside_edge_point[0, 0])))
    j = int(np.argmin(np.abs(coords - 0.0)))
    assert long_reach[i, j, i] > 0   # 깎여서 바깥
    assert short_reach[i, j, i] < 0  # 남아 있음


def test_helicoid_volume_matches_rounded_cube_without_gaps():
    edge, r = 150.0, 15.0
    built = b.build(s.Helicoid(edge=edge, corner_radius=r, gap_depth=1e-6, gap_width=1e-6, resolution=96))
    inner = edge - 2 * r
    exact = inner ** 3 + 6 * inner ** 2 * r + 3 * math.pi * inner * r ** 2 + 4 / 3 * math.pi * r ** 3
    volume = next(d["value"] for d in built.derived if d["name"] == "volume")
    assert volume == pytest.approx(exact, rel=1e-2)  # 격자 등값면 + 매끄럽게 하기의 오차
    grooved = b.build(s.Helicoid(edge=edge, corner_radius=r, resolution=96))
    assert next(d["value"] for d in grooved.derived if d["name"] == "volume") < volume


def test_helicoid_warns_when_mesh_cannot_resolve_gaps():
    assert "chiral_mesh_too_coarse" in codes(b.build(s.Helicoid(edge=300, gap_width=8, resolution=32)))
    assert "chiral_mesh_too_coarse" not in codes(b.build(s.Helicoid()))


def test_rod_stack_rules():
    built = b.build(s.RodStack(rods=3, twist=30, separation=60, diameter=30, length=100))
    dirs = built.physics["rods"]["directions"]
    angle = math.degrees(math.atan2(-dirs[1][2], dirs[1][0]))
    assert angle == pytest.approx(30)
    assert "chiral_rods_overlap" in codes(b.build(s.RodStack(separation=20, diameter=30)), "error")
    assert "chiral_rod_too_thick" in codes(b.build(s.RodStack(length=30, diameter=40, separation=60)), "error")
    assert "chiral_twist_near_achiral" in codes(b.build(s.RodStack(twist=88)))
    with pytest.raises(ValidationError):
        s.RodStack(twist=90)


def test_lattice_overlap_rules():
    assert "chiral_units_overlap" in codes(b.build(s.Gammadion(period=500)), "error")
    assert "chiral_units_overlap" in codes(b.build(s.HelixArray(period=500)), "error")
    assert "chiral_turns_overlap" in codes(b.build(s.HelixArray(wire_diameter=600, pitch=500, period=5000)), "error")
    assert "chiral_planar_without_substrate" in codes(b.build(s.Gammadion(substrate_thickness=0)))
    one = b.build(s.Gammadion(nx=1, ny=1))
    many = b.build(s.Gammadion(nx=4, ny=2))
    assert many.parts[0][2].shape[0] == 8 * one.parts[0][2].shape[0]


def test_cpl_conventions():
    """양의 헬리시티: z = 0 에서 시간이 지나면 x̂ → ŷ 로 돈다(받는 쪽에서 보면 시계 반대 = 관측자 기준 왼원편광).
    한 순간 전기장 끝은 왼손 나선이다."""
    c = s.CplBeam(helicity="positive", wavelength=500, periods=2, amplitude=50, phase=0)
    built = b.build(c)
    assert built.measured_handedness == "left"
    assert b.build(s.CplBeam(helicity="negative")).measured_handedness == "right"
    # 식 그대로: 시간 t 에서 z = 0 의 장 = A[cos(−ωt), −h sin(−ωt)] = A[cos ωt, h sin ωt]
    omega_t = math.radians(30)
    field = np.array([math.cos(-omega_t), -1 * math.sin(-omega_t)])
    assert field[0] > 0 and field[1] > 0  # x̂ 에서 ŷ 쪽으로
    derived = {d["name"]: d["value"] for d in b.build(s.CplBeam(wavelength=520)).derived}
    assert derived["photon_energy"] == pytest.approx(1239.841984 / 520, rel=1e-6)
    assert derived["frequency"] == pytest.approx(299792458 / 520e-9 / 1e12, rel=1e-6)
    tips = all_verts(built)
    assert tips[:, 2].min() < -c.periods * c.wavelength / 2 + 1  # 진행 축을 따라 길이 그대로


def test_ciss_spin_markers_only_when_set():
    assert "spin" not in [p[0] for p in b.build(s.CissDevice()).parts]
    assert "spin" in [p[0] for p in b.build(s.CissDevice(preferred_spin="parallel")).parts]
    assert "chiral_schematic" in codes(b.build(s.CissDevice()), "info")


# --- 화면 파일과 짝 ---

FRONT = Path(__file__).resolve().parents[2] / "frontend" / "src"


def test_frontend_texts_cover_every_field_choice_value_and_issue():
    text = (FRONT / "i18n" / "locales" / "chiral" / "en.ts").read_text(encoding="utf-8")
    keys = set(re.findall(r'^\s*"([^"]+)":', text, re.M))
    missing = []
    for name, model in s.MODELS.items():
        missing += [k for k in (f"chiral.model.{name}", f"chiral.about.{name}", f"chiral.handNote.{name}") if k not in keys]
        for field, info in model.model_fields.items():
            if field == "model":
                continue
            if f"chiral.field.{field}" not in keys:
                missing.append(f"chiral.field.{field}")
            for value in getattr(info.annotation, "__args__", ()) if str(info.annotation).startswith("typing.Literal") else ():
                if f"chiral.choice.{field}.{value}" not in keys:
                    missing.append(f"chiral.choice.{field}.{value}")
        for d in b.build(model()).derived:
            if f"chiral.derived.{d['name']}" not in keys:
                missing.append(f"chiral.derived.{d['name']}")
    source = (Path(b.__file__)).read_text(encoding="utf-8")
    for code in re.findall(r'\.issue\(\s*"(?:error|warning|info)",\s*"([a-z_]+)"', source):
        if f"issue.{code}" not in keys:
            missing.append(f"issue.{code}")
    for preset in PRESETS:
        if f"chiral.presetName.{preset['id']}" not in keys:
            missing.append(preset["id"])
    for kind in s.Source.model_fields["kind"].annotation.__args__:
        if f"chiral.sourceKind.{kind}" not in keys:
            missing.append(kind)
    assert missing == []


def test_frontend_hand_fields_match_server():
    text = (FRONT / "features" / "editor" / "chirality" / "structures" / "catalog.ts").read_text(encoding="utf-8")
    found = {m[0]: (m[1], (m[2], m[3])) for m in re.findall(r'(\w+): \{ field: "(\w+)", values: \["(\w+)", "(\w+)"\] \}', text)}
    assert found == {name: (s.HAND_FIELD[name], s.HAND_VALUES[s.HAND_FIELD[name]]) for name in s.MODELS}


# --- 견본 ---

def test_presets_validate_and_cite():
    for preset in PRESETS:
        model = s.MODELS[preset["model"]]
        structure = model.model_validate(preset["structure"])
        for name, source in preset["sources"].items():
            assert name in model.model_fields
            src = s.Source.model_validate(source)
            assert src.quote and src.page and src.label
            assert getattr(structure, name) == src.value
        assert set(preset["unstated"]).isdisjoint(preset["sources"])
        assert not codes(b.build(structure), "error")


# --- API ---

@pytest.mark.asyncio
async def test_catalog_lists_fields_units_and_presets(client):
    res = await client.get("/chiral/catalog")
    assert res.status_code == 200
    body = res.json()
    models = {m["model"]: m for m in body["models"]}
    assert set(models) == set(s.MODELS)
    helix = {f["name"]: f for f in models["particle_helix"]["fields"]}
    assert helix["pitch"]["unit"] == "nm" and helix["pitch"]["exclusive_min"] == 0
    assert helix["handedness"]["type"] == "choice" and helix["handedness"]["choices"] == ["right", "left"]
    assert helix["count"]["type"] == "integer" and helix["count"]["min"] == 2
    assert models["cpl_beam"]["hand_field"] == "helicity" and models["cpl_beam"]["conceptual"] is True
    assert models["helicoid"]["approximate"] is True
    assert body["presets"][0]["id"] == "kuzyk2012_au_helix"
    assert body["roles"]["main"]["color"] is None


@pytest.mark.asyncio
async def test_build_endpoint_returns_decodable_meshes(client):
    for name in s.MODELS:
        res = await client.post("/chiral/build", json={"structure": {"model": name}})
        assert res.status_code == 200, name
        body = res.json()
        assert body["unit"] == "nm" and body["bounds"]
        for part in body["parts"]:
            positions = np.frombuffer(base64.b64decode(part["positions"]), "<f4")
            indices = np.frombuffer(base64.b64decode(part["indices"]), "<u4")
            assert len(positions) == part["vertices"] * 3
            assert len(indices) == part["triangles"] * 3
            assert indices.max() < part["vertices"]
    bad = await client.post("/chiral/build", json={"structure": {"model": "particle_helix", "pitch": -1}})
    assert bad.status_code == 422
    unknown = await client.post("/chiral/build", json={"structure": {"model": "teapot"}})
    assert unknown.status_code == 422


def chiral_object(structure: dict, sources: dict | None = None, oid: str = "np") -> dict:
    return {"id": oid, "name": "helix", "type": "geometry",
            "shape": {"kind": "chiral", "chiral": structure, "sources": sources or {}}}


def test_scene_accepts_chiral_shapes_and_checks_sources():
    preset = PRESETS[0]
    scene = Scene.model_validate({"objects": [chiral_object(preset["structure"], preset["sources"])]})
    assert scene.objects[0].shape.chiral.pitch == 57
    assert scene.objects[0].shape.sources["pitch"].page == 312
    with pytest.raises(ValidationError):
        Scene.model_validate({"objects": [chiral_object(preset["structure"], {"colour": {"kind": "user"}})]})
    with pytest.raises(ValidationError):
        Scene.model_validate({"objects": [{"id": "b", "name": "b", "type": "geometry",
                                           "shape": {"kind": "box", "sources": {"pitch": {"kind": "user"}}}}]})
    defaulted = Scene.model_validate({"objects": [{"id": "c", "name": "c", "type": "geometry", "shape": {"kind": "chiral"}}]})
    assert defaulted.objects[0].shape.chiral.model == "particle_helix"


@pytest.mark.asyncio
async def test_render_package_uses_same_meshes_and_nm(client, app, tmp_path):
    from app.projects.models import Project
    from app.render import package
    from app.render.router import build_plan

    project = await make_project(client, "Chiral render")
    obj = chiral_object({"model": "particle_helix"})
    obj["material"] = {"base_color": "#d4a017", "roughness": 0.3, "metalness": 1.0}
    current = (await client.get(f"/projects/{project['id']}")).json()
    res = await client.put(f"/projects/{project['id']}/scene", json={
        "scene": {"objects": [obj], "camera": {"position": [0, 0, 150], "target": [0, 0, 0], "fov": 50}},
        "base_revision": current["scene_revision"],
    })
    assert res.status_code == 200, res.text
    async with app.state.db.sessions() as session:
        plan = await build_plan(session, app.state.storage, await session.get(Project, project["id"]))
    out = tmp_path / "pkg"
    out.mkdir()
    settings = {"resolution": "custom", "width": 64, "height": 32, "output": "png", "still": True, "time": 0, "fps": None,
                "duration": None, "samples": 1, "shading": "flat", "shadows": "none", "anti_aliasing": "standard",
                "denoise": False, "transparent": False}
    report = package.build(plan, out, settings, 1_000_000)
    pkg = json.loads((out / "package.json").read_text(encoding="utf-8"))
    roles = {p["role"]: p for p in pkg["pieces"]}
    assert set(roles) == {"main", "scaffold"}
    assert roles["main"]["material"]["metalness"] == 1.0
    assert roles["scaffold"]["opacity_scale"] == pytest.approx(0.35)
    expected = b.build(s.ParticleHelix())
    with np.load(out / roles["main"]["file"]) as data:
        assert np.allclose(data["positions"], expected.parts[0][1], atol=1e-4)
    assert report["length_unit"] == "nm"
