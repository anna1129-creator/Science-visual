"""글로 만들기(글 → 그래프 · 모식도 · 3D 장면): 원문 대조 · 확인 안 된 값 표시 · 제출처 잠금 · 견적 → 승인 → 실행."""

import json

import pytest
from helpers import make_project
from test_ai_tasks import _flow
from test_imageedit import set_venue
from test_papers import FakeClient, _approve

from app.ai import from_text

TEXT = ("Gold nanorods were grown for 10, 20 and 40 min. Their lengths were 52 nm, 68 nm and 91 nm, respectively. "
        "The absorbance at 520 nm was 1.2 × 10^-1 for the first sample.")


def test_numbers_and_quotes():
    assert from_text.value_in_quote(91, "lengths were 52 nm, 68 nm and 91 nm") is True
    assert from_text.value_in_quote(0.12, "absorbance was 1.2 × 10^-1") is True
    assert from_text.value_in_quote(-3.5, "a shift of −3.5 eV") is True
    assert from_text.value_in_quote(1234, "about 1,234 particles") is True
    assert from_text.value_in_quote(90, "lengths were 52 nm, 68 nm and 91 nm") is False
    assert from_text.value_in_quote("Sample A", "for sample a we saw") is True


def test_check_chart_marks_unverified_cells():
    result = {"columns": [{"key": "Time", "name": "Time", "unit": "min", "kind": "number"},
                          {"key": "Length", "name": "Length", "unit": "nm", "kind": "number"}],
              "rows": [{"cells": [{"column": "Time", "value": 10, "label": None, "quote": "were grown for 10, 20 and 40 min", "page": None},
                                  {"column": "Length", "value": 52, "label": None, "quote": "Their lengths were 52 nm, 68 nm and 91 nm", "page": None}]},
                       {"cells": [{"column": "Time", "value": 20, "label": None, "quote": "were grown for 10, 20 and 40 min", "page": None},
                                  {"column": "Length", "value": 70, "label": None, "quote": "Their lengths were 52 nm, 68 nm and 91 nm", "page": None}]},
                       {"cells": [{"column": "Time", "value": 40, "label": None, "quote": "grown for a full 40 min", "page": None},
                                  {"column": "Nope", "value": 1, "label": None, "quote": "x", "page": None}]}],
              "chart": {"kind": "line", "x": "Time", "y": ["Length", "Nope"], "title": "Length vs time"}, "notes": ""}
    out = from_text.check_chart(result, [TEXT])
    assert [c["key"] for c in out["columns"]] == ["time", "length"]
    rows = out["rows"]
    assert rows[0]["cells"]["length"]["verified"] is True
    assert rows[1]["cells"]["length"]["reason"] == "value_not_in_quote"  # 70 은 원문에 없음
    assert rows[2]["cells"]["time"]["reason"] == "quote_not_found" and "nope" not in rows[2]["cells"]
    assert out["chart"] == {"kind": "line", "x": "time", "y": ["length"], "title": "Length vs time"}
    assert out["counts"] == {"cells": 5, "verified": 3}


@pytest.mark.asyncio
async def test_text_to_chart_flow(client, app):
    app.state.paper_client = FakeClient({"columns": [{"key": "t", "name": "Time", "unit": "min", "kind": "number"}],
                                         "rows": [{"cells": [{"column": "t", "value": 10, "label": None, "quote": "grown for 10, 20 and 40 min", "page": None}]}],
                                         "chart": {"kind": "scatter", "x": "t", "y": [], "title": ""}, "notes": ""})
    project = await make_project(client, "Text chart")
    await _approve(client, project["id"])
    out = await _flow(client, project["id"], "text_to_chart", {"text": TEXT, "instruction": ""})
    assert out["rows"][0]["cells"]["t"]["verified"] is True and out["cost_job"]["title"] == "AI text to chart"


@pytest.mark.asyncio
async def test_text_to_schematic_flow(client, app):
    layer = {"kind": "arrow", "x1": 10, "y1": 50, "x2": 150, "y2": 50, "color": "#1f77b4", "width": 4, "head": 16}
    app.state.paper_client = FakeClient({"reply": "Drew the growth step.", "patch": [
        {"op": "add", "path": "/layers/-", "value_json": json.dumps(layer)},
        {"op": "add", "path": "/layers/-", "value_json": json.dumps({"kind": "text", "x": 20, "y": 10, "text": "Seed", "size": 18})},
        {"op": "add", "path": "/ops/-", "value_json": json.dumps({"kind": "erase", "x": 0, "y": 0, "w": 5, "h": 5, "color": "#ffffff"})}]})
    project = await make_project(client, "Schematic")
    await _approve(client, project["id"])
    doc = {"content": "illustration", "layers": [], "adjust": {}, "ops": [], "calibration": None, "dpi": 300}
    out = await _flow(client, project["id"], "text_to_schematic", {"text": "seed grows into a rod", "doc": doc, "context": {"width": 800, "height": 400}})
    assert [layer["kind"] for layer in out["proposed"]["layers"]] == ["arrow", "text"]
    assert [r["path"] for r in out["rejected"]] == ["/ops/-"]


@pytest.mark.asyncio
async def test_text_to_scene_flow_checks_sources(client, app):
    rod = {"id": "rod", "name": "Gold nanorod", "type": "geometry", "shape": {"kind": "box", "size": [91, 20, 20]},
           "material": {"base_color": "#d4af37", "roughness": 0.3, "metalness": 1}}
    app.state.paper_client = FakeClient({"reply": "Built one rod.", "patch": [
        {"op": "add", "path": "/objects/-", "value_json": json.dumps(rod)}],
        "sources": [{"path": "/objects/0/shape/size/0", "quote": "Their lengths were 52 nm, 68 nm and 91 nm", "page": None},
                    {"path": "/objects/0/shape/size/1", "quote": "Their lengths were 52 nm, 68 nm and 91 nm", "page": None}]})
    project = await make_project(client, "Text scene")
    await _approve(client, project["id"])
    out = await _flow(client, project["id"], "text_to_scene", {"text": TEXT, "doc": {"objects": []}})
    assert out["proposed"]["objects"][0]["name"] == "Gold nanorod"
    assert [s["verified"] for s in out["sources"]] == [True, False]  # 폭 20 은 인용에 없음
    assert out["sources"][1]["reason"] == "value_not_in_quote"


@pytest.mark.asyncio
async def test_from_text_inputs_and_venue_lock(client):
    project = await make_project(client, "From text checks")
    url = f"/projects/{project['id']}/ai/text_to_chart/estimate"
    empty = await client.post(url, data={"payload": json.dumps({"text": "  "})})
    assert empty.status_code == 422 and empty.json()["detail"]["code"] == "ai_needs_text"
    long = await client.post(url, data={"payload": json.dumps({"text": "x" * 30001})})
    assert long.status_code == 422 and long.json()["detail"]["code"] == "ai_text_too_large"
    nodoc = await client.post(f"/projects/{project['id']}/ai/text_to_scene/estimate", data={"payload": json.dumps({"text": TEXT})})
    assert nodoc.status_code == 422 and nodoc.json()["detail"]["code"] == "ai_payload_invalid"
    await set_venue(client, project["id"], "nature_portfolio")
    for task in ("text_to_chart", "text_to_schematic", "text_to_scene"):
        locked = await client.post(f"/projects/{project['id']}/ai/{task}/estimate", data={"payload": json.dumps({"text": TEXT})})
        assert locked.status_code == 409 and locked.json()["detail"]["code"] == "ai_locked_by_venue"
