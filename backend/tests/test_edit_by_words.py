"""말로 고치기(edit_by_words): 값 목록 적용 · 거절 이유 · 고칠 수 없는 곳 · 제출처 잠금 · 견적 → 승인 → 실행 흐름."""

import json

import pytest
from helpers import make_project
from test_ai_tasks import _flow
from test_imageedit import set_venue
from test_papers import FakeClient, _approve

from app.ai import edit_patch

ARROW = {"id": "arrow_1", "kind": "arrow", "x1": 10, "y1": 10, "x2": 50, "y2": 50, "color": "#000000", "width": 4, "head": 20}
SPEC = {"content": "research_image", "layers": [ARROW], "adjust": {}, "ops": [], "calibration": None, "dpi": 300}


def _p(op: str, path: str, value=None) -> dict:
    return {"op": op, "path": path, "value_json": "" if op == "remove" else json.dumps(value)}


def test_image_patch_applies_and_fills_defaults():
    out = edit_patch.apply("image", SPEC, [
        _p("replace", "/layers/0/color", "#ff0000"),
        _p("add", "/layers/-", {"kind": "text", "x": 5, "y": 5, "text": "a", "bold": True}),
        _p("replace", "/adjust/brightness", 10),
    ])
    assert out["rejected"] == [] and len(out["applied"]) == 3
    layers = out["proposed"]["layers"]
    assert layers[0]["color"] == "#ff0000" and layers[0]["id"] == "arrow_1"
    assert layers[1]["id"].startswith("ai_") and layers[1]["size"] == 48 and layers[1]["font"] == "sans"
    assert out["proposed"]["adjust"]["brightness"] == 10
    assert SPEC["layers"][0]["color"] == "#000000"  # 원본은 그대로


def test_image_patch_rejects_one_line_keeps_the_rest():
    out = edit_patch.apply("image", SPEC, [
        _p("replace", "/layers/0/color", "red"),  # 색 형식 틀림
        _p("replace", "/calibration", {"pixel_size": 2, "unit": "nm"}),  # 사람만
        _p("add", "/ops/-", {"kind": "erase", "x": 0, "y": 0, "w": 5, "h": 5, "color": "#ffffff"}),  # 사람만
        _p("replace", "/layers/7/color", "#00ff00"),  # 없는 레이어
        _p("move", "/layers/0", None),
        _p("replace", "/layers/0/width", 8),
    ])
    assert [r["path"] for r in out["rejected"]] == ["/layers/0/color", "/calibration", "/ops/-", "/layers/7/color", "/layers/0"]
    assert out["rejected"][1]["reason"].startswith("PermissionError")
    assert out["applied"] == [{"op": "replace", "path": "/layers/0/width"}]
    assert out["proposed"]["layers"][0]["width"] == 8 and out["proposed"]["layers"][0]["color"] == "#000000"


def test_scene_patch_guards_data_and_sources():
    scene = {"objects": [{"id": "o1", "name": "Au", "type": "geometry", "shape": {"kind": "sphere"}}]}
    out = edit_patch.apply("scene", scene, [
        _p("replace", "/view/background", "#000000"),
        _p("replace", "/objects/0/material/base_color", "#d4af37"),
        _p("add", "/objects/0/data", {"dataset_id": 1}),
        _p("add", "/objects/-", {"id": "d1", "name": "x", "type": "dataset"}),
        _p("replace", "/publication/venue", "nature_portfolio"),
        _p("add", "/animation/captions/-", {"start": 0, "end": 3, "title": "Gold nanosphere"}),
    ])
    assert [r["path"] for r in out["rejected"]] == ["/objects/0/data", "/objects/-", "/publication/venue"]
    proposed = out["proposed"]
    assert proposed["view"]["background"] == "#000000" and proposed["objects"][0]["material"]["base_color"] == "#d4af37"
    assert proposed["animation"]["captions"][0]["title"] == "Gold nanosphere"


def test_compact_scene_hides_long_arrays():
    scene = {"objects": [{"id": "t", "name": "t", "type": "geometry", "shape": {"kind": "tube", "tube": {"points": [[0, 0, 0]] * 500}}}],
             "publication": {"venue": None}}
    small = edit_patch.compact_scene(scene)
    assert small["objects"][0]["shape"]["tube"]["points"] == "<500 points, not editable>" and "publication" not in small
    assert len(scene["objects"][0]["shape"]["tube"]["points"]) == 500


@pytest.mark.asyncio
async def test_edit_by_words_flow(client, app):
    reply = {"reply": "화살표를 빨갛게 바꿨어요.", "patch": [_p("replace", "/layers/0/color", "#ff0000"), _p("replace", "/calibration", None)]}
    app.state.paper_client = FakeClient(reply)
    project = await make_project(client, "Words")
    await _approve(client, project["id"])
    out = await _flow(client, project["id"], "edit_by_words", {"target": "image", "instruction": "화살표를 빨갛게", "doc": SPEC})
    assert out["reply"] == "화살표를 빨갛게 바꿨어요."
    assert out["proposed"]["layers"][0]["color"] == "#ff0000"
    assert [r["path"] for r in out["rejected"]] == ["/calibration"]
    sent = app.state.paper_client.messages.calls[-1]["messages"][0]["content"][-1]["text"]
    assert '"guide"' in sent and '"instruction": "화살표를 빨갛게"' in sent


@pytest.mark.asyncio
async def test_edit_by_words_checks_input_and_venue(client, app):
    app.state.paper_client = FakeClient({"reply": "", "patch": []})
    project = await make_project(client, "Words lock")
    pid = project["id"]
    bad = await client.post(f"/projects/{pid}/ai/edit_by_words/estimate", data={"payload": json.dumps({"target": "image", "instruction": "", "doc": SPEC})})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "ai_payload_invalid"
    broken = {**SPEC, "layers": [{**ARROW, "color": "red"}]}
    bad = await client.post(f"/projects/{pid}/ai/edit_by_words/estimate", data={"payload": json.dumps({"target": "image", "instruction": "x", "doc": broken})})
    assert bad.status_code == 422
    await set_venue(client, pid, "nature_portfolio")
    locked = await client.post(f"/projects/{pid}/ai/edit_by_words/estimate", data={"payload": json.dumps({"target": "image", "instruction": "x", "doc": SPEC})})
    assert locked.status_code == 409 and locked.json()["detail"]["code"] == "ai_locked_by_venue"


CHART = {"id": "chart_1", "table_id": "0123456789ab", "kind": "line", "x": "t", "series": [{"y": "v"}]}


def test_chart_patch_guards_table_and_columns():
    out = edit_patch.apply("chart", CHART, [
        _p("replace", "/kind", "scatter"),
        _p("replace", "/texts/title", "Absorbance over time"),
        _p("replace", "/series/0/color", "#d62728"),
        _p("replace", "/log_y", True),
        _p("replace", "/table_id", "ffffffffffff"),  # 데이터는 사람만
        _p("add", "/filters/-", {"column": "v", "op": ">", "value": 1}),
        _p("add", "/series/-", {"y": "nope"}),  # 표에 없는 열
        _p("replace", "/style/font_size", 99),  # 범위 밖
    ], {"columns": ["t", "v", "err"]})
    assert [r["path"] for r in out["rejected"]] == ["/table_id", "/filters/-", "/series/-", "/style/font_size"]
    assert out["rejected"][2]["reason"].startswith("ValueError: unknown column: nope")
    chart = out["proposed"]
    assert chart["kind"] == "scatter" and chart["log_y"] is True and chart["series"][0]["color"] == "#d62728"
    assert chart["texts"]["title"] == "Absorbance over time" and chart["table_id"] == "0123456789ab"


@pytest.mark.asyncio
async def test_chart_target_checks_input(client):
    project = await make_project(client)
    body = {"target": "chart", "instruction": "x", "doc": {"id": "c"}}
    resp = await client.post(f"/projects/{project['id']}/ai/edit_by_words/estimate", data={"payload": json.dumps(body)})
    assert resp.status_code == 422 and resp.json()["detail"]["code"] == "ai_payload_invalid"
