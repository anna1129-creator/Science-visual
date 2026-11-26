import asyncio
import queue
import subprocess
import threading
import time
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.datasets.issues import DataError
from app.datasets.router import _register
from app.db import utcnow
from app.deps import get_runner, get_session, get_settings, get_storage
from app.errors import api_error
from app.jobs.runner import Hooks, JobCancelled, JobRunner, Step
from app.jobs.schemas import JobOut
from app.projects.models import Project
from app.simulations import openfoam
from app.simulations.models import Simulation
from app.storage.local import LocalStorage
from app.types import Strict

router = APIRouter(tags=["simulations"])
TAIL = 60
POLL = 1.5


class CavityParams(Strict):
    """덮개 구동 공동: 덮개 속도(m/s) · 동점성 계수(m²/s) · 격자(N × N) · 끝 시각 · 저장 간격(s)."""

    lid_velocity: float = Field(1.0, gt=0, le=100)
    viscosity: float = Field(0.01, ge=1e-7, le=10)
    cells: int = Field(20, ge=4, le=200)
    end_time: float = Field(0.5, gt=0, le=100)
    write_interval: float = Field(0.1, gt=0, le=100)


class SimulationIn(BaseModel):
    kind: Literal["cavity"] = "cavity"
    params: CavityParams = CavityParams()


class SimulationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    job_id: int | None
    kind: str
    params: dict
    plan: dict
    engine: dict
    status: str
    dataset_id: int | None
    log: list
    error: dict | None
    created_at: datetime
    finished_at: datetime | None


class SimulationJob(BaseModel):
    simulation: SimulationOut
    job: JobOut


_engine: dict | None = None


async def engine_status(refresh: bool = False) -> dict:
    """WSL · OpenFOAM 상태(처음 한 번 찾고 기억, 설치 뒤에는 refresh)."""
    global _engine
    if _engine is None or refresh:
        _engine = await asyncio.to_thread(openfoam.detect)
    return _engine


_warming: asyncio.Task | None = None
CHECKING = {"wsl": None, "distro": None, "openfoam": None, "available": None, "checking": True}


def cached_engine() -> dict:
    """기다리지 않는 상태: 이미 찾았으면 그 값, 아니면 뒤에서 찾기 시작하고 '확인 중'(WSL 첫 실행은 1~2분 걸림)."""
    global _warming
    if _engine is not None:
        return _engine
    if _warming is None or _warming.done():
        _warming = asyncio.get_running_loop().create_task(engine_status())
    return CHECKING


@router.get("/simulations/engine")
async def get_engine(refresh: bool = Query(False)):
    """계산 엔진 상태."""
    return await engine_status(refresh)


@router.post("/simulations/plan")
async def plan_simulation(body: SimulationIn):
    """실행 전에 계산 값(Re · Δt · 저장 수) 보기."""
    computed = openfoam.plan(body.params.model_dump())
    if computed["steps"] > openfoam.MAX_STEPS:
        raise api_error(422, "simulation_too_many_steps", steps=computed["steps"], limit=openfoam.MAX_STEPS)
    return computed


def _steps(state: dict) -> list[Step]:
    def run(state: dict) -> None:
        """WSL 안에서 예제를 복사 · 수정 · 실행하고 결과 zip 을 저장소로 가져온다."""
        cmd = ["wsl.exe", "-d", state["engine"]["distro"], "--exec", "bash", state["script_unix"]]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=openfoam.FLAGS)
        lines: queue.Queue = queue.Queue()

        def pump() -> None:
            for raw in proc.stdout:
                lines.put(openfoam._decode(raw).rstrip())
            lines.put(None)

        threading.Thread(target=pump, daemon=True).start()
        last_check = last_report = time.monotonic()
        tail: list[str] = []
        while True:
            try:
                line = lines.get(timeout=POLL)
            except queue.Empty:
                line = ""
            if line is None:
                break
            if line:
                tail = (tail + [line])[-TAIL:]
                frac = openfoam.progress_of(line, state["params"]["end_time"])
                if frac is not None and time.monotonic() - last_report > 1.0:
                    last_report = time.monotonic()
                    state["progress"](frac, line)
            if time.monotonic() - last_check >= POLL:
                last_check = time.monotonic()
                if state["cancelled"]():
                    subprocess.run(["wsl.exe", "-d", state["engine"]["distro"], "--exec", "bash", "-c",
                                    f'kill -TERM -- -$(ps -o pgid= $(cat "{state["work"]}/pid") | tr -d " ") 2>/dev/null || true'],
                                   capture_output=True, timeout=30, creationflags=openfoam.FLAGS)
                    proc.kill()
                    state["tail"] = tail
                    raise JobCancelled()
        code = proc.wait()
        state["tail"] = tail
        if code != 0 or not any(line.startswith("SVS_DONE") for line in tail):
            message = next((l for l in reversed(tail) if "SVS_ERROR" in l or "FOAM FATAL" in l), " | ".join(tail[-5:]))
            raise DataError("simulation_failed", message=message[:600])
        if not state["result"].is_file():
            raise DataError("simulation_no_result")

    return [Step("solve", run)]


@router.post("/projects/{project_id}/simulations", status_code=202, response_model=SimulationJob)
async def start_simulation(
    project_id: int,
    body: SimulationIn,
    session: AsyncSession = Depends(get_session),
    storage: LocalStorage = Depends(get_storage),
    runner: JobRunner = Depends(get_runner),
    settings: Settings = Depends(get_settings),
):
    """OpenFOAM 계산 시작(WSL). 끝나면 결과 케이스를 데이터로 올려 검증한다."""
    project = await session.get(Project, project_id)
    if project is None:
        raise api_error(404, "project_not_found")
    engine = await engine_status()
    if not engine["available"]:
        raise api_error(503, "simulation_unavailable")
    params = body.params.model_dump()
    computed = openfoam.plan(params)
    if computed["steps"] > openfoam.MAX_STEPS:
        raise api_error(422, "simulation_too_many_steps", steps=computed["steps"], limit=openfoam.MAX_STEPS)
    sim = Simulation(project_id=project_id, kind=body.kind, params=params, plan=computed, engine=engine, log=[])
    session.add(sim)
    await session.flush()
    steps = _steps({})
    job = await runner.create(session, "simulation", steps, project_id=project_id)
    sim.job_id = job.id
    await session.commit()
    folder = storage.root / "simulations" / str(sim.id)
    folder.mkdir(parents=True, exist_ok=True)
    result = folder / "result.zip"
    work = openfoam.work_dir(sim.id)
    run_script = folder / "run.sh"
    text = openfoam.script(params, computed, engine["bashrc"], work, openfoam.windows_to_wsl(str(result.resolve())))
    run_script.write_bytes(text.encode("utf-8") + b"\n")
    state = {
        "params": params,
        "engine": engine,
        "work": work,
        "result": result,
        "script_unix": openfoam.windows_to_wsl(str(run_script.resolve())),
    }
    runner.start(job.id, steps, state, _hooks(runner, storage, settings, sim.id, project_id))
    return {"simulation": sim, "job": job}


def _hooks(runner: JobRunner, storage: LocalStorage, settings: Settings, sim_id: int, project_id: int) -> Hooks:
    async def finish(status: str, state: dict, **fields) -> None:
        async with runner.db.sessions() as session:
            sim = await session.get(Simulation, sim_id)
            if sim is None:
                return
            sim.status = status
            sim.finished_at = utcnow()
            sim.log = state.get("tail", [])
            for name, value in fields.items():
                setattr(sim, name, value)
            await session.commit()

    async def on_success(state: dict) -> None:
        content = state["result"].read_bytes()
        sha256, size = storage.save_bytes(content)
        async with runner.db.sessions() as session:
            project = await session.get(Project, project_id)
            registered = await _register(
                session, runner, storage, settings, project, f"cavity_sim{sim_id}.zip", sha256, size,
                ("simulation_result", {"simulation_id": sim_id, "solver": "OpenFOAM", "sha256": sha256}),
            )
            dataset_id = registered["dataset"].id
        await finish("ready", state, dataset_id=dataset_id)

    async def on_failure(state: dict, error: dict) -> None:
        await finish("failed", state, error=error)

    async def on_cancel(state: dict) -> None:
        await finish("cancelled", state)

    return Hooks(on_success, on_failure, on_cancel)


@router.get("/simulations", response_model=list[SimulationOut])
async def list_simulations(project_id: int | None = Query(None), session: AsyncSession = Depends(get_session)):
    query = select(Simulation).order_by(Simulation.id.desc())
    if project_id is not None:
        query = query.where(Simulation.project_id == project_id)
    return list(await session.scalars(query))


@router.get("/simulations/{simulation_id}", response_model=SimulationOut)
async def get_simulation(simulation_id: int, session: AsyncSession = Depends(get_session)):
    sim = await session.get(Simulation, simulation_id)
    if sim is None:
        raise api_error(404, "simulation_not_found")
    return sim
