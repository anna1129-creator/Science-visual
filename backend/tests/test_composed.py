"""부품 조립 구조: 식 · 입체 · 되풀이 · 깎기 · 씌우기, AI 답 검사, 장면 · 그림까지."""

import copy
import json
import math

import numpy as np
import pytest
from pydantic import ValidationError

from app.chiral import builders
from app.composed import expr, reader, repeat
from app.composed.examples import EXAMPLES, example
from app.composed.schema import Composed
from app.composed.variants import changed
from app.papers import extract
from app.storyboard import build as sb_build
from app.storyboard.schema import Storyboard
from tests.parts_reading import HOLLOW_CARRIER, SOLAR_CELL, TEXT
from tests.test_papers import make_pdf


def made(parts: list[dict], **rest):
    return builders.build(Composed.model_validate({"parts": parts, **rest}))


def volume(built, name=None) -> float:
    return next(d["value"] for d in built.derived if d["name"] == "part_volume" and (name is None or d["label"] == name))


def solid(kind, dims=None, **rest):
    return {"kind": kind, "dims": dims or {}, **rest}


# --- 식 ---

def test_expressions_compute_and_refuse_code():
    scope = {"edge": 100.0, "gap": 4.0}
    assert expr.number("edge / 2 - gap", scope) == 46
    assert expr.number("sqrt(edge) * sin(30)", scope) == pytest.approx(5)
    assert expr.number("gap ^ 2", scope) == 16
    for bad in ("__import__('os')", "edge.real", "edge[0]", "unknown + 1", "1 / 0", "edge ** 99", "lambda: 1", "(-8) ** 0.5"):
        with pytest.raises(expr.ExprError):
            expr.number(bad, scope)


# --- 모양 ---

@pytest.mark.parametrize(("shape", "want"), [
    (solid("sphere", {"radius": 10}), 4 / 3 * math.pi * 1000),
    (solid("box", {"x": 10, "y": 20, "z": 30}), 6000),
    (solid("cylinder", {"radius": 5, "height": 20}), math.pi * 500),
    (solid("cone", {"bottom": 6, "top": 0, "height": 10}), math.pi * 120),
    (solid("capsule", {"radius": 5, "length": 30}), math.pi * 25 * 20 + 4 / 3 * math.pi * 125),
    (solid("torus", {"radius": 20, "tube": 4}), 2 * math.pi ** 2 * 20 * 16),
    (solid("prism", {"sides": 6, "radius": 10, "height": 5}), 3 * math.sqrt(3) / 2 * 100 * 5),
    (solid("polyhedron", facets=[{"h": 1, "k": 0, "l": 0, "distance": 5}]), 1000),
    (solid("polyhedron", facets=[{"h": 1, "k": 1, "l": 1, "distance": 10 / math.sqrt(3)}]), 4 / 3 * 1000),
    (solid("extrude", {"height": 3}, points=[[0, 0], [10, 0], [10, 10], [5, 5], [0, 10]]), 225),
    (solid("revolve", {}, points=[[5, 0], [8, 0], [8, 4], [5, 4]]), math.pi * (64 - 25) * 4),
])
def test_solids_have_their_textbook_volume_meshed_directly_and_on_the_grid(shape, want):
    assert volume(made([{"id": "a", "solid": shape}])) == pytest.approx(want, rel=0.02)
    far = solid("sphere", {"radius": 0.5}, position=[500, 0, 0])  # 아무것도 깎지 않는 깎기 → 격자로 만듦
    assert volume(made([{"id": "a", "solid": shape, "cuts": [far]}])) == pytest.approx(want, rel=0.04)


def test_cut_hollow_and_coat():
    ball = solid("sphere", {"radius": 10})
    assert volume(made([{"id": "a", "solid": ball, "hollow": 2}])) == pytest.approx(4 / 3 * math.pi * (1000 - 512), rel=0.03)
    half = solid("box", {"x": 40, "y": 40, "z": 20}, position=[0, 0, 10])
    assert volume(made([{"id": "a", "solid": ball, "cuts": [half]}])) == pytest.approx(2 / 3 * math.pi * 1000, rel=0.03)
    coated = made([{"id": "a", "label": "core", "solid": ball}, {"id": "b", "label": "coat", "coat": {"of": "a", "thickness": 3}}])
    assert volume(coated, "coat") == pytest.approx(4 / 3 * math.pi * (2197 - 1000), rel=0.06)
    assert not coated.issues


def test_coat_follows_every_copy_of_its_core():
    row = solid("sphere", {"radius": 5}, repeats=[{"kind": "grid", "dims": {"nx": 3, "dx": 30}}])
    built = made([{"id": "a", "solid": row}, {"id": "b", "coat": {"of": "a", "thickness": 2}}])
    assert [d["value"] for d in built.derived if d["name"] == "part_copies"] == [3, 3]
    assert built.bounds()[1] == pytest.approx(37, abs=0.3)


def test_symmetry_groups_are_rotations():
    for name, count in (("cubic", 24), ("tetrahedral", 12), ("fourfold", 4)):
        group = repeat.group(name)
        assert len(group) == count and all(np.linalg.det(m) == pytest.approx(1) for m in group)
        keys = {tuple(np.round(m, 6).ravel() + 0.0) for m in group}
        assert len(keys) == count and all(tuple(np.round(a @ b, 6).ravel() + 0.0) in keys for a in group for b in group)  # 닫혀 있음


def test_off_centre_grooves_make_a_chiral_particle():
    right, left = (builders.build(Composed.model_validate({**EXAMPLES["chiral_cube"], "handedness": h, "resolution": 48})) for h in ("right", "left"))
    r, m = right.parts[0][1], left.parts[0][1]
    assert np.allclose(r * [1, 1, -1], m)
    assert 0.5 * 180 ** 3 < volume(right) < 0.85 * 180 ** 3


def test_a_value_reshapes_every_part_that_uses_it():
    raw = copy.deepcopy(EXAMPLES["microneedles"])
    raw["values"][0]["value"] = 900
    assert builders.build(Composed.model_validate(raw)).bounds()[3] == pytest.approx(900)
    assert builders.build(example("microneedles")).bounds()[3] == pytest.approx(600)


@pytest.mark.parametrize("name", list(EXAMPLES))
def test_examples_build_without_problems(name):
    built = builders.build(example(name).model_copy(update={"resolution": 48}))
    assert not [i for i in built.issues if i["level"] == "error"]
    assert len(built.parts) == len(example(name).parts)


def test_bad_parts_are_left_out_with_a_reason():
    built = made([{"id": "a", "solid": solid("sphere", {"radius": 5})}, {"id": "b", "solid": solid("sphere", {"radius": "missing"})},
                  {"id": "c", "solid": solid("sphere", {"radius": 1}, repeats=[{"kind": "grid", "dims": {"nx": 5000, "ny": 5000}}])}])
    assert [i["params"]["reason"] for i in built.issues] == ["expr_unknown_name", "too_many_copies"] and len(built.parts) == 1
    for wrong in ({"id": "a", "solid": solid("sphere", {"size": 3})}, {"id": "a"}, {"id": "a", "coat": {"of": "later", "thickness": 1}}):
        with pytest.raises(ValidationError):
            Composed.model_validate({"parts": [wrong]})


# --- AI 답 ---

def read(payload: dict) -> dict:
    return extract.finish(copy.deepcopy(payload), make_pdf([TEXT]), {"input_tokens": 1, "output_tokens": 1}, "test", None)


def test_ai_is_never_offered_a_list_of_models():
    subject = extract.SCHEMA["properties"]["storyboard"]["properties"]["subject"]["properties"]
    assert subject["model"]["enum"] == ["composed"]
    for name in ("helicoid", "gammadion", "rod_stack", "particle_helix"):
        assert name not in extract.SYSTEM and name not in json.dumps(extract.SCHEMA)


def test_reading_keeps_good_parts_and_checks_quotes():
    result = read(SOLAR_CELL)
    assert [p["id"] for p in result["structure"]["parts"]] == ["glass_slide", "ito_film", "sno2", "perovskite", "spiro", "contacts"]
    assert result["structure_notes"][0]["code"] == "structure_part_dropped" and "nothing" in result["structure_notes"][0]["problem"]
    values = {v["name"]: v for v in result["structure"]["values"]}
    assert values["pvk"]["verified"] is True and values["pvk"]["basis"] == "stated_in_text"
    assert values["glass"]["basis"] == "assumed" and values["glass"]["quote"] == "" and values["glass"]["verified"] is None
    assert {v["note"] for v in result["values"]} == {"ITO thickness", "Perovskite thickness", "Hole transport layer", "Gold contact"}
    assert [s["kind"] for s in result["storyboard"]["shots"]] == ["intro", "add_parts", "add_parts", "note", "vary"]  # 못 만드는 동작은 자막만


def test_invented_quote_is_not_verified():
    raw = copy.deepcopy(SOLAR_CELL)
    raw["structure"]["values"][4]["quote"] = "The perovskite layer was 900 nm thick"
    assert {v["name"]: v for v in read(raw)["structure"]["values"]}["pvk"]["verified"] is False


def test_nothing_usable_gives_no_structure():
    composed, notes = reader.to_composed({"values": [], "parts": [{"id": "x", "shape_json": "not json"}]})
    assert composed is None and notes


def test_sizes_written_outside_dims_are_moved_in_and_the_raw_answer_is_kept():
    """AI 가 치수를 dims 밖에 적어도 부품을 버리지 않는다. 모르는 칸은 그대로 걸린다."""
    ball = {"solid": {"kind": "sphere", "radius": 50, "label": "mold"}, "cuts": [
        {"kind": "sphere", "dims": {"radius": 3}, "note": "pore", "repeats": [{"kind": "on_sphere", "count": 30, "dims": {"radius": 50}}]}]}
    raw = {"values": [], "parts": [{"id": "mold", "shape_json": json.dumps(ball)},
                                   {"id": "odd", "shape_json": json.dumps({"solid": {"kind": "sphere", "dims": {"radius": 5}, "rotate": 30}})}]}
    composed, notes = reader.to_composed(raw)
    assert [p.id for p in composed.parts] == ["mold"] and composed.parts[0].cuts[0].repeats[0].dims == {"count": 30, "radius": 50}
    assert [n["code"] for n in notes] == ["structure_part_dropped"] and "rotate" in notes[0]["problem"]
    result = read(SOLAR_CELL)
    assert result["raw"] == SOLAR_CELL
    assert read(result["raw"])["structure"] == result["structure"]


def test_changing_the_metal_changes_the_finished_one_not_the_template_or_the_seed():
    ball = lambda i, r, m: {"id": i, "material": m, "solid": solid("sphere", {"radius": r})}  # noqa: E731
    composed = Composed.model_validate({"parts": [ball("template", 9, "Au"), ball("seed", 3, "Au"), ball("shell", 9, "Ag")], "show": ["seed", "shell"]})
    metals = lambda **k: [p["material"] for p in changed(composed, material="Pt", **k)["parts"]]  # noqa: E731
    assert metals() == ["Au", "Au", "Pt"] and metals(among=["template"]) == ["Pt", "Pt", "Ag"]


# --- 영상 ---

def visible_at(scene: dict, t: float) -> set[str]:
    out = set()
    for track in scene["animation"]["tracks"]:
        last = [k for k in track["transform"] if k["time"] <= t + 1e-6][-1]
        if last["visible"] and last["opacity"] > 0.5:
            out.add(track["object_id"])
    return out


def test_layers_appear_in_order():
    scene, _ = sb_build.build(Storyboard.model_validate(read(SOLAR_CELL)["storyboard"]))
    assert visible_at(scene, 1.0) == {"subject"}  # 유리 + ITO
    assert visible_at(scene, 5.9) == {"subject", "part_sno2", "part_perovskite", "part_spiro"}
    assert "part_contacts" in visible_at(scene, 8.9)
    subject = next(o for o in scene["objects"] if o["id"] == "subject")
    assert subject["shape"]["chiral"]["show"] == ["glass_slide", "ito_film"]
    compared = [o for o in scene["objects"] if o["id"].startswith("vary")]
    assert len(compared) == 3 and not any(o["visible"] for o in compared)  # 편집 화면에서는 숨김
    assert {o["id"] for o in compared} <= visible_at(scene, scene["animation"]["duration"] - 0.5)  # 영상에서는 보임


def test_show_parts_swaps_growth_stages():
    ball = lambda r: {"solid": solid("sphere", {"radius": r})}  # noqa: E731
    composed = {"parts": [{"id": "seed", **ball(3)}, {"id": "middle", **ball(8)}, {"id": "final", **ball(20)}], "show": ["final"]}
    shot = {"duration": 4, "title": "x"}
    board = {"title": "Growth", "subject": {"model": "composed", "composed": composed}, "shots": [
        {"kind": "show_parts", "parts": ["seed"], **shot}, {"kind": "show_parts", "parts": ["middle"], **shot}, {"kind": "show_parts", "parts": ["final"], **shot}]}
    scene, _ = sb_build.build(Storyboard.model_validate(board))
    assert [visible_at(scene, t) for t in (1.0, 7.9, 11.9)] == [{"part_seed"}, {"part_middle"}, {"part_final"}]


# --- 논문 그림 ---

def test_figure_shows_parts_present_in_each_step():
    from app.imageedit.schemas import ImageEditSpec
    from app.paperfigure import compose, plan

    made_plan = plan.plan(read(HOLLOW_CARRIER), "")
    assert [n.look.parts for n in made_plan.nodes][:3] == [("ps",), ("ps", "silica"), ("silica",)]
    assert [n.inputs for n in made_plan.nodes] == [[], [0], [1], [2], [3], [4]]
    made_plan.nodes, made_plan.comparisons = made_plan.nodes[:3], []
    drawn = compose.compose(made_plan)
    ImageEditSpec.model_validate({"content": "illustration", "layers": drawn["layers"], "links": drawn["links"]})
    names = {layer["group"]: set() for layer in drawn["layers"]}
    for layer in drawn["layers"]:
        names[layer["group"]].add(layer["name"].split(" – ")[0])
    assert "Polystyrene template" in names["step1"] and "Mesoporous silica" not in names["step1"]
    assert {"Polystyrene template", "Mesoporous silica"} <= names["step2"]
    assert "Polystyrene template" not in names["step3"]
    texts = [layer["text"] for layer in drawn["layers"] if layer["kind"] == "text"]
    assert "120 nm" in texts and "≈ 12 nm" in texts and "9 nm" not in texts  # 논문에 없는 값은 적지 않는다


def test_library_summary_tells_what_was_left_out(tmp_path):
    from app.papers import library

    library.save_read(tmp_path, sha256="a" * 64, file="x.pdf", pages=1, kind="structure", project_id=1, provider="gemini", focus="", result=read(SOLAR_CELL))
    kept = library.listing(tmp_path)[0]["reads"][0]["structure_notes"]
    assert [n["code"] for n in kept] == ["structure_part_dropped"]
