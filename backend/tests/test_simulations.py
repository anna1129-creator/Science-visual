import pytest
from helpers import make_project

from app.simulations import openfoam
from app.simulations import router as sim_router

PARAMS = {"lid_velocity": 1.0, "viscosity": 0.01, "cells": 20, "end_time": 0.5, "write_interval": 0.1}


def test_plan_courant_and_reynolds():
    p = openfoam.plan(PARAMS)
    assert p["dx"] == pytest.approx(0.005)
    assert p["delta_t"] == pytest.approx(0.0025)
    assert p["steps"] == 200 and p["write_every"] == 40 and p["writes"] == 6
    assert p["reynolds"] == pytest.approx(10)
    assert p["notes"] == []
    high = openfoam.plan({**PARAMS, "viscosity": 1e-5})
    assert high["reynolds"] == pytest.approx(10000)
    assert high["notes"][0]["code"] == "simulation_high_reynolds"


def test_script_quotes_values_and_handles_both_openfoam_forks():
    text = openfoam.script(PARAMS, openfoam.plan(PARAMS), "/opt/openfoam13/etc/bashrc", openfoam.work_dir(7), "/mnt/c/x/result.zip")
    assert 'WORK="$HOME/svs_runs/7"' in text and "set -e -o pipefail" in text
    assert "incompressibleFluid/cavity" in text and "icoFoam/cavity/cavity" in text
    assert "s/(20 20 1)/(20 20 1)/" in text
    assert "-entry deltaT -set 0.0025" in text and "-entry writeInterval -set 40" in text
    assert "'uniform (1 0 0)'" in text and "-entry nu -set 0.01" in text
    assert "simulationType -set laminar" in text
    assert "SVS_DONE" in text and "/mnt/c/x/result.zip" in text


def test_helpers():
    assert openfoam.windows_to_wsl(r"C:\svs\backend\storage\simulations\3\result.zip") == "/mnt/c/svs/backend/storage/simulations/3/result.zip"
    assert openfoam.progress_of("Time = 0.25", 0.5) == 0.5
    assert openfoam.progress_of("Time = 0.25s", 0.5) == 0.5
    assert openfoam.progress_of("Courant Number mean: 0", 0.5) is None
    assert openfoam._decode("Ubuntu\r\n".encode("utf-16-le")).strip() == "Ubuntu"
    assert openfoam._decode(b"Ubuntu\n").strip() == "Ubuntu"


@pytest.mark.asyncio
async def test_plan_endpoint_and_limits(client):
    res = await client.post("/simulations/plan", json={"params": PARAMS})
    assert res.status_code == 200 and res.json()["steps"] == 200
    res = await client.post("/simulations/plan", json={"params": {**PARAMS, "cells": 200, "end_time": 100, "lid_velocity": 100}})
    assert res.status_code == 422 and res.json()["detail"]["code"] == "simulation_too_many_steps"
    res = await client.post("/simulations/plan", json={"params": {**PARAMS, "cells": 2}})
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_start_needs_engine(client, monkeypatch):
    async def missing(refresh: bool = False):
        return {"wsl": False, "distro": None, "openfoam": None, "bashrc": None, "available": False}

    monkeypatch.setattr(sim_router, "engine_status", missing)
    project = await make_project(client)
    res = await client.post(f"/projects/{project['id']}/simulations", json={"params": PARAMS})
    assert res.status_code == 503 and res.json()["detail"]["code"] == "simulation_unavailable"


ENGINE = openfoam.detect()


@pytest.mark.skipif(not ENGINE["available"], reason="WSL + OpenFOAM not installed")
@pytest.mark.asyncio
async def test_real_cavity_run_imports_result(client, app):
    project = await make_project(client)
    res = await client.post(f"/projects/{project['id']}/simulations", json={"params": {**PARAMS, "cells": 8, "end_time": 0.05, "write_interval": 0.025}})
    assert res.status_code == 202, res.text
    await app.state.runner.drain()
    sim = (await client.get(f"/simulations/{res.json()['simulation']['id']}")).json()
    assert sim["status"] == "ready", sim
    await app.state.runner.drain()
    data = (await client.get(f"/datasets/{sim['dataset_id']}")).json()
    assert data["status"] == "ready", data["report"]
    assert data["meta"]["foam"]["times"][-1] == pytest.approx(0.05)
    assert data["meta"]["n_cells"] == 64
