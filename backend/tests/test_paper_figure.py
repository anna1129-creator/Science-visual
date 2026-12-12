"""읽은 논문 → 편집할 수 있는 그림: 단계 · 갈래 · 값 · 비교가 논문마다 다르게 나오는지(AI 호출 없음)."""

import pytest

from app.imageedit.schemas import ImageEditSpec
from app.paperfigure import compose, plan
from app.papers import library

SHA = "ab" * 32


def step(order, name, conditions=""):
    return {"order": order, "name": name, "conditions": conditions, "page": order, "quote": "", "verified": True}


def board(**extra):
    return {"title": "Gold particles", "reference": "A et al.", "shots": [],
            "subject": {"model": "helicoid", "material": "Au", "handedness": "left", "params": []}, **extra}


MOLD = {"steps": [step(1, "Au helicoid template synthesis", "HAuCl4 and L-glutathione at 30 °C for 2 h"), step(2, "Silica coating", "TEOS, ethanol"),
                  step(3, "Au etching", "aqua regia, 30 min, leaving an Au seed"), step(4, "Ag growth", "ascorbic acid"), step(5, "Silica etching", "NaOH")],
        "values": [{"field": "edge", "value": 160, "unit": "nm", "basis": "measured_from_figure", "page": 2, "note": ""}],
        "storyboard": board(shots=[{"kind": "compare_materials", "title": "Au and Ag", "subtitle": "", "metals": ["Au", "Ag"]}])}
BRANCH = {"steps": [step(1, "Preparation of CTAC-stabilized Au nanoclusters", "NaBH4"), step(2, "Growth of octahedral seeds", "38 nm octahedra"),
                    step(3, "Preparation of CTAB-stabilized Au nanoclusters", "NaBH4"), step(4, "Growth of cubic seeds"),
                    step(5, "Chiral growth of helicoids", "octahedral or cubic seeds")],
          "values": [], "storyboard": board()}


def test_shell_states_follow_the_steps():
    looks = [n.look for n in plan.plan(MOLD, "").nodes]
    assert [(x.shell, x.cavity, x.metal) for x in looks] == [
        (False, False, "Au"), (True, False, "Au"), (True, True, "Au"), (True, False, "Ag"), (False, False, "Ag")]
    assert looks[2].seed


def test_two_seeds_make_two_lanes_that_meet():
    nodes = plan.plan(BRANCH, "").nodes
    assert [n.inputs for n in nodes] == [[], [0], [], [2], [1, 3]]
    assert [n.look.shape for n in nodes] == ["cluster", "octahedron", "cluster", "cube", "subject"]
    assert nodes[1].size == "38 nm"
    lanes = compose._lanes(nodes)
    assert lanes[0][1] != lanes[2][1]


def test_settings_prefer_the_reaction_over_storage():
    assert plan.settings_in("Store at 4 °C. Stir at 30 °C for 10 s, then keep for 2 h") == ["30 °C", "2 h"]


def test_chemical_formulas_get_low_digits():
    assert compose.chemical("HAuCl4, NaBH4 and CTAB, Fig. 2, L-GSH") == "HAuCl₄, NaBH₄ and CTAB, Fig. 2, L-GSH"


def test_papers_give_different_valid_figures():
    made = [compose.compose(plan.plan(r, "")) for r in (MOLD, BRANCH)]
    texts = [{x["text"] for x in m["layers"] if x["kind"] == "text"} for m in made]
    for m in made:
        spec = ImageEditSpec.model_validate({"content": "illustration", "layers": m["layers"], "links": m["links"]})
        assert len(spec.links) >= 4
        assert len({layer.id for layer in spec.layers}) == len(spec.layers)
        for layer in m["layers"]:
            if layer["kind"] == "text":
                assert 0 <= layer["x"] and layer["x"] + compose.text_width(layer["text"], layer["bold"]) * layer["size"] <= m["width"]
    assert "≈ 160 nm" in texts[0] and "38 nm" in texts[1]
    assert texts[0] != texts[1] and made[0]["height"] != 0


@pytest.mark.asyncio
async def test_create_from_library(client, settings):
    read = library.save_read(settings.storage_dir, sha256=SHA, file="a.pdf", pages=3, kind="structure", project_id=1, provider="x", focus="", result=MOLD)
    project = (await client.post("/projects", json={"name": "P"})).json()["id"]
    base = f"/papers/library/{SHA}/reads/{read['id']}/figure"
    png = await client.get(base + ".png")
    assert png.status_code == 200 and png.content.startswith(b"\x89PNG")
    doc = (await client.post(base, json={"project_id": project})).json()
    assert doc["name"] == "Gold particles" and doc["spec"]["paper"] == {"sha256": SHA, "read_id": read["id"]} and len(doc["spec"]["layers"]) > 40
    assert (await client.put(f"/image-docs/{doc['id']}", json={"name": "B", "spec": doc["spec"]})).status_code == 200
    assert (await client.get(f"/image-docs/{doc['id']}/export?format=svg")).status_code == 200
    assert (await client.post(f"/papers/library/{SHA}/reads/20200101000000_aaaaaa/figure", json={"project_id": project})).status_code == 404


@pytest.mark.asyncio
async def test_empty_reading_is_explained(client, settings):
    read = library.save_read(settings.storage_dir, sha256=SHA, file="a.pdf", pages=3, kind="structure", project_id=1, provider="x", focus="",
                             result={"values": [], "steps": [], "storyboard": None})
    got = await client.get(f"/papers/library/{SHA}/reads/{read['id']}/figure.png")
    assert got.status_code == 422 and got.json()["detail"]["code"] == "paper_figure_empty"
