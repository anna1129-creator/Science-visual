import pytest
from sqlalchemy import select

from app.datasets.models import Dataset
from app.jobs.models import Job
from app.main import recover


@pytest.mark.asyncio
async def test_health(client, app):
    body = (await client.get("/health")).json()
    assert body["status"] == "ok"
    assert body["database"] == app.state.db.kind
    assert body["storage"] == "local"
    assert body["job_runner"] == "in-process"
    assert set(body["libraries"]) == {"vtk", "pyvista", "numpy", "rdkit"}


@pytest.mark.asyncio
async def test_capabilities_only_marks_real_formats(client):
    body = (await client.get("/capabilities")).json()
    implemented = sorted(f["ext"] for f in body["formats"] if f["implemented"])
    assert implemented == ["csv", "mol", "pdb", "sdf", "vti", "vtk", "vtp", "vtu", "zip"]
    assert {f["ext"] for f in body["formats"]} >= {"json", "stl", "pdb", "nii", "dcm", "png", "h5"}


@pytest.mark.asyncio
async def test_capabilities_features_up_to_phase5(client):
    features = (await client.get("/capabilities")).json()["features"]
    done = sorted(name for name, f in features.items() if f["implemented"])
    assert done == [
        "ai_assistant", "animation_studio", "command_assistant", "dashboard", "data_visualization_studio", "molecule_chirality", "node_editor",
        "presets", "project_library", "publication_figure_studio", "render_queue", "scalar_field", "scientific_simulation_lab",
        "streamlines", "time_series", "undo_redo", "vector_field", "volume_rendering",
    ]
    assert all(f["phase"] in (1, 2, 3, 4, 5, 6, None) for f in features.values() if f["implemented"])
    assert features["ai_assistant"]["implemented"] is True


@pytest.mark.asyncio
async def test_capabilities_analyses(client):
    kinds = [a["kind"] for a in (await client.get("/capabilities")).json()["analyses"]]
    assert kinds == ["threshold", "contour", "slice", "streamlines", "glyphs", "volume", "surface"]


@pytest.mark.asyncio
async def test_capabilities_limits_and_samples(client):
    body = (await client.get("/capabilities")).json()
    assert body["limits"] == {
        "max_upload_mb": 5, "max_display_points": 1000, "max_display_triangles": 100000, "max_volume_voxels": 8388608,
    }
    assert [s["name"] for s in body["samples"]] == ["sphere_surface", "wave_points", "distance_grid", "swirl_field", "l_alanine"]
    assert all(s["formula"] for s in body["samples"])


@pytest.mark.asyncio
async def test_cors_allows_frontend(client):
    res = await client.options(
        "/projects", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET"}
    )
    assert res.headers["access-control-allow-origin"] == "http://localhost:3000"


@pytest.mark.asyncio
async def test_cors_rejects_other_origin(client):
    res = await client.get("/health", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in res.headers


@pytest.mark.asyncio
async def test_recover_closes_unfinished_work(app):
    async with app.state.db.sessions() as session:
        session.add(Dataset(project_id=1, filename="a.csv", format="csv", sha256="0" * 64, size=1, status="processing"))
        session.add(Dataset(project_id=1, filename="b.csv", format="csv", sha256="1" * 64, size=1, status="ready"))
        session.add(Job(kind="validate", status="running"))
        await session.commit()
    await recover(app.state.db)
    async with app.state.db.sessions() as session:
        datasets = list(await session.scalars(select(Dataset).order_by(Dataset.id)))
        job = await session.scalar(select(Job))
    assert [d.status for d in datasets] == ["failed", "ready"]
    assert datasets[0].report["issues"][0]["code"] == "server_restarted"
    assert job.status == "failed"


@pytest.mark.asyncio
async def test_unknown_routes_404(client):
    assert (await client.get("/projects/999")).json()["detail"] == {"code": "project_not_found", "params": {}}
    assert (await client.get("/datasets/999")).status_code == 404
    assert (await client.get("/jobs/999")).status_code == 404


@pytest.mark.asyncio
async def test_capabilities_render_tools(client):
    render = (await client.get("/capabilities")).json()["render"]
    assert render["engine"] == "cycles" and render["outputs"] == ["mp4", "png", "tiff"]
    assert render["engines"] == ["cycles", "eevee"] and render["devices"] == ["auto", "cpu", "cuda", "optix"]
    assert render["targets"] == ["local", "cloud_package"]
    assert render["available"] is False
    assert render["ffmpeg"].startswith("ffmpeg version")


@pytest.mark.asyncio
async def test_capabilities_simulation_engine(client):
    first = (await client.get("/simulations/engine")).json()  # 찾은 뒤에는 기능 목록에도 그 값
    sim = (await client.get("/capabilities")).json()["simulation"]
    assert sim["available"] == first["available"]
    assert set(sim) >= {"wsl", "distro", "openfoam", "available", "cases"}
    assert sim["cases"] == ["cavity"]
