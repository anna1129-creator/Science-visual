import io
import zipfile

import numpy as np
import pytest
from foam_case import case_zip
from helpers import floats, issue_codes, make_project, ready

from app.openfoam import reader


def test_units_from_dimensions():
    assert reader.unit_from_dimensions([0, 1, -1, 0, 0, 0, 0]) == "m s^-1"
    assert reader.unit_from_dimensions([0, 2, -2, 0, 0, 0, 0]) == "m^2 s^-2"
    assert reader.unit_from_dimensions([1, -1, -2, 0, 0, 0, 0]) == "kg m^-1 s^-2"
    assert reader.unit_from_dimensions([0, 0, 0, 1, 0, 0, 0]) == "K"
    assert reader.unit_from_dimensions([0, 0, 0, 0, 0, 0, 0]) == "1"
    assert reader.unit_from_dimensions([0, 1]) is None


def _zip(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


@pytest.mark.asyncio
async def test_case_validates_with_times_units_and_cell_values(client, app):
    project = await make_project(client)
    data = await ready(client, app, project["id"], "cavity.zip", case_zip())
    assert data["status"] == "ready", data["report"]
    meta = data["meta"]
    assert meta["foam"]["times"] == [0.0, 0.5] and meta["foam"]["shown_time"] == 0.5
    assert set(meta["foam"]["patches"]) == {"patch/movingWall", "patch/fixedWalls", "patch/frontAndBack"}
    assert meta["n_cells"] == 16 and meta["coordinates"]["length_unit"] == "m"
    units = {v["key"]: (v["unit"], v["unit_source"]) for v in meta["variables"]}
    assert units == {"cell:p": ("m^2 s^-2", "file"), "cell:U": ("m s^-1", "file")}
    p = next(v for v in meta["variables"] if v["key"] == "cell:p")
    assert (p["min"][0], p["max"][0]) == (0.0, 1.5 * 15)
    assert "foam_times" in issue_codes(data, "info")
    assert data["display"]["kind"] == "mesh"


@pytest.mark.asyncio
async def test_split_into_vtu_series_keeps_cell_values(client, app):
    project = await make_project(client)
    case = await ready(client, app, project["id"], "cavity.zip", case_zip())
    res = await client.post(f"/datasets/{case['id']}/foam-split")
    assert res.status_code == 202, res.text
    await app.state.runner.drain()
    parts = [(await client.get(f"/datasets/{item['dataset']['id']}")).json() for item in res.json()]
    assert [p["filename"] for p in parts] == ["cavity_t0.vtu", "cavity_t0.5.vtu"]
    assert all(p["status"] == "ready" for p in parts)
    assert [p["meta"]["time"]["min"] for p in parts] == [0.0, 0.5]
    late = next(v for v in parts[1]["meta"]["variables"] if v["key"] == "cell:p")
    assert late["max"][0] == pytest.approx(22.5)
    made = (await client.get(f"/projects/{project['id']}/series")).json()
    assert [(s["name"], s["dataset_ids"], s["times"]) for s in made] == [("cavity", [parts[0]["id"], parts[1]["id"]], [0.0, 0.5])]
    assert made[0]["time_source"] == "field"
    events = (await client.get(f"/datasets/{parts[1]['id']}/events")).json()
    assert any(e["kind"] == "foam_time_extracted" and e["detail"]["time"] == 0.5 for e in events)
    analysis = await client.post(f"/datasets/{parts[1]['id']}/analyses", json={"params": {"kind": "threshold", "variable": "cell:p", "lower": 0, "upper": 5}})
    assert analysis.status_code in (200, 202), analysis.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("content", "code"),
    [
        (b"not a zip", "foam_not_zip"),
        (_zip({"../evil.txt": b"x"}), "foam_unsafe_path"),
        (_zip({"C:/evil.txt": b"x"}), "foam_unsafe_path"),
        (_zip({"readme.txt": b"no case here"}), "foam_case_not_found"),
    ],
)
async def test_bad_archives(client, app, content, code):
    project = await make_project(client)
    data = await ready(client, app, project["id"], "case.zip", content)
    assert data["status"] == "failed"
    assert code in issue_codes(data, "error")


@pytest.mark.asyncio
async def test_two_cases_in_one_zip_rejected(client, app):
    project = await make_project(client)
    one = zipfile.ZipFile(io.BytesIO(case_zip("a")))
    two = zipfile.ZipFile(io.BytesIO(case_zip("b")))
    merged = _zip({**{n: one.read(n) for n in one.namelist()}, **{n: two.read(n) for n in two.namelist()}})
    data = await ready(client, app, project["id"], "two.zip", merged)
    assert "foam_multiple_cases" in issue_codes(data, "error")


@pytest.mark.asyncio
async def test_split_needs_a_case(client, app):
    project = await make_project(client)
    csv = await ready(client, app, project["id"], "p.csv", b"x,y,z\n0,0,0\n1,1,1\n")
    res = await client.post(f"/datasets/{csv['id']}/foam-split")
    assert res.status_code == 422 and res.json()["detail"]["code"] == "foam_split_needs_case"


@pytest.mark.asyncio
async def test_display_values_are_cell_values(client, app):
    project = await make_project(client)
    data = await ready(client, app, project["id"], "cavity.zip", case_zip(nx=2, ny=2))
    index = next(v["index"] for v in data["display"]["variables"] if v["key"] == "cell:p")
    values = floats((await client.get(f"/datasets/{data['id']}/display/values/{index}")).content)
    assert set(np.round(values, 6).tolist()) <= {0.0, 1.5, 3.0, 4.5}
