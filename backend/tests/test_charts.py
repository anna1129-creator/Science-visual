"""데이터 시각화 스튜디오: 표 올리기(CSV · 엑셀) · 열 정보 · 원본 보존 · 거르기 기록 · 맞춤 · 내보내기 · 영상 · AI 작업 형식."""

import io

import pandas as pd
import pytest
from helpers import make_project

from app.ai import tasks
from app.charts import service as charts

CSV = "time [s],temperature [K],error [K],group\n0,300,1.5,a\n1,302,1.4,a\n2,304.1,1.6,b\n3,305.9,1.5,b\n4,,1.5,b\n5,310.2,1.7,a\n"


def _spec(table_id: str, **extra) -> dict:
    return {"id": "c1", "table_id": table_id, "kind": "line", "x": "time [s]",
            "series": [{"y": "temperature [K]", "error": "error [K]", "color": "#e0605e"}], **extra}


@pytest.mark.asyncio
async def test_table_upload_keeps_original_and_describes_columns(client, app):
    project = await make_project(client, "Charts")
    res = await client.post(f"/projects/{project['id']}/tables", files={"file": ("run1.csv", CSV.encode(), "text/csv")})
    assert res.status_code == 201, res.text
    meta = res.json()
    cols = {c["key"]: c for c in meta["columns"]}
    assert meta["rows"] == 6 and cols["temperature [K]"]["unit"] == "K" and cols["temperature [K]"]["missing"] == 1
    assert cols["group"]["dtype"] == "text" and cols["time [s]"]["min"] == 0
    raw = app.state.settings.storage_dir / "tables" / str(project["id"]) / meta["id"] / "raw.csv"
    assert raw.read_bytes() == CSV.encode()  # 원본 그대로
    shown = (await client.get(f"/projects/{project['id']}/tables/{meta['id']}")).json()
    assert len(shown["preview"]) == 6 and shown["preview"][4][1] is None  # 빈칸은 빈칸으로
    bad = await client.post(f"/projects/{project['id']}/tables", files={"file": ("x.txt", b"a,b", "text/plain")})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "table_bad_format"


@pytest.mark.asyncio
async def test_chart_data_logs_filters_and_skips_blanks(client):
    project = await make_project(client, "Charts 2")
    meta = (await client.post(f"/projects/{project['id']}/tables", files={"file": ("run1.csv", CSV.encode(), "text/csv")})).json()
    spec = _spec(meta["id"], filters=[{"column": "time [s]", "op": ">=", "value": 1}], stats={"fit": "linear", "mean_line": True})
    out = (await client.post(f"/projects/{project['id']}/charts/data", json=spec)).json()
    steps = [s["step"] for s in out["log"]]
    assert steps == ["raw", "filter", "skip_missing"]
    assert out["log"][1]["rows_before"] == 6 and out["log"][1]["rows_after"] == 5
    s = out["series"][0]
    assert s["x"] == [1, 2, 3, 5] and s["error"] == [1.4, 1.6, 1.5, 1.7]  # 빈칸 행은 그리지 않음(값을 만들지 않음)
    assert out["y_label"] == "temperature [K]" and out["stats"]["fit"]["n"] == 4
    assert out["stats"]["fit"]["r2"] > 0.99
    unknown = await client.post(f"/projects/{project['id']}/charts/data", json=_spec(meta["id"], x="nope"))
    assert unknown.status_code == 422 and unknown.json()["detail"]["code"] == "chart_unknown_column"


@pytest.mark.asyncio
async def test_excel_and_exports(client):
    project = await make_project(client, "Charts 3")
    buf = io.BytesIO()
    pd.DataFrame({"x": [1, 2, 3, 4], "y [mV]": [0.1, 0.4, 0.9, 1.6]}).to_excel(buf, index=False)
    meta = (await client.post(f"/projects/{project['id']}/tables", files={"file": ("cv.xlsx", buf.getvalue(), "application/octet-stream")})).json()
    spec = {"id": "c2", "table_id": meta["id"], "kind": "scatter", "x": "x", "series": [{"y": "y [mV]"}],
            "texts": {"title": "CV", "caption": "n = 4", "caption_on": True}}
    png = await client.post(f"/projects/{project['id']}/charts/export?format=png", json=spec)
    assert png.status_code == 200 and png.content[:4] == b"\x89PNG"
    svg = await client.post(f"/projects/{project['id']}/charts/export?format=svg", json=spec)
    assert b"<svg" in svg.content[:500] and b"CV" in svg.content  # 글자는 글자로
    video = await client.post(f"/projects/{project['id']}/charts/video", json={**spec, "animate": {"enabled": True, "seconds": 1}})
    assert video.status_code == 200 and video.content[4:8] == b"ftyp"


def test_fit_needs_three_numeric_points():
    assert charts.fit_line([1, 2], [1, 2]) is None
    assert charts.fit_line(["a", "b", "c"], [1, 2, 3]) is None
    fit = charts.fit_line([0, 1, 2], [1, 3, 5])
    assert fit["slope"] == pytest.approx(2) and fit["intercept"] == pytest.approx(1) and fit["r2"] == pytest.approx(1)


def test_ai_tasks_for_data_and_simulation_have_schemas():
    for task in ("data_columns", "sim_conditions"):
        assert task in tasks.TASKS and tasks.SCHEMAS[task]["type"] == "object" and "never" in tasks.SYSTEM[task].lower()
