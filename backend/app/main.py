import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import update

from app import APP_VERSION
from app.ai.router import router as ai_router
from app.analysis.models import Derivation
from app.analysis.router import router as analysis_router
from app.assistant.router import router as assistant_router
from app.charts.router import router as charts_router
from app.chiral.router import router as chiral_router
from app.cinematic.router import router as cinematic_router
from app.config import Settings
from app.costs import models as _cost_models  # noqa: F401  (표 만들기)
from app.costs.router import router as costs_router
from app.datasets.models import Dataset
from app.datasets.router import router as datasets_router
from app.db import Database
from app.figures.router import router as figures_router
from app.imageedit.router import router as imageedit_router
from app.paperfigure.router import router as paperfigure_router
from app.vectorimport.router import router as vectorimport_router
from app.final.router import router as final_router
from app.genmedia.router import router as genmedia_router
from app.gpu import models as _gpu_models  # noqa: F401  (표 만들기)
from app.gpu.router import router as gpu_router
from app.image3d.router import router as image3d_router
from app.jobs.models import Job  # noqa: F401
from app.jobs.router import router as jobs_router
from app.jobs.runner import JobRunner, fail_unfinished
from app.papers.router import router as papers_router
from app.rag.router import router as rag_router
from app.presets.router import router as presets_router
from app.projects.router import router as projects_router
from app.publication.router import router as publication_router
from app.render.models import Render
from app.render.router import router as render_router
from app.series.router import router as series_router
from app.simsolvers.router import router as simsolvers_router
from app.simulations.models import Simulation
from app.simulations.router import router as simulations_router
from app.storage.local import LocalStorage
from app.storyboard.router import router as storyboard_router
from app.system.router import router as system_router

EXPOSED_HEADERS = [
    "X-SVS-Count", "X-SVS-Components", "X-SVS-Method", "X-SVS-Derived-At", "X-SVS-Dimensions", "Content-Disposition",
]


async def recover(db: Database) -> None:
    """서버가 꺼질 때 돌던 작업 · 데이터를 실패로 닫기."""
    async with db.sessions() as session:
        await fail_unfinished(session)
        await session.execute(
            update(Dataset)
            .where(Dataset.status == "processing")
            .values(status="failed", report={"steps": {}, "issues": [{"level": "error", "code": "server_restarted", "params": {}}]})
        )
        await session.execute(
            update(Derivation)
            .where(Derivation.status == "processing")
            .values(status="failed", error={"code": "server_restarted", "params": {}})
        )
        await session.execute(
            update(Render).where(Render.status == "processing").values(status="failed", error={"code": "server_restarted", "params": {}})
        )
        await session.execute(
            update(Simulation).where(Simulation.status == "processing").values(status="failed", error={"code": "server_restarted", "params": {}})
        )
        await session.commit()


def _warm_up(settings: Settings) -> None:
    """서버를 켜자마자 느린 검사(WSL · OpenFOAM, Blender · ffmpeg 버전)를 뒤에서 시작해 첫 화면이 기다리지 않게."""
    import asyncio

    from app.render.router import tool_versions
    from app.simulations.router import cached_engine

    cached_engine()
    asyncio.get_running_loop().create_task(tool_versions(settings))


def create_app(settings: Settings | None = None) -> FastAPI:
    """앱 만들기. uvicorn app.main:create_app --factory 로 실행."""
    real_server = settings is None  # 시험에서는 Settings 를 넘김 → 미리 검사하지 않음
    settings = settings or Settings.from_env()
    db = Database(settings.database_url)
    storage = LocalStorage(settings.storage_dir)
    runner = JobRunner(db, settings.max_jobs)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        """켤 때 테이블 · 복구, 끌 때 연결 닫기."""
        await db.create_all()
        await recover(db)
        if real_server:
            _warm_up(settings)
        yield
        await db.dispose()

    app = FastAPI(title="Science Visual Studio API", version=APP_VERSION, lifespan=lifespan)
    app.state.settings = settings
    app.state.db = db
    app.state.storage = storage
    app.state.runner = runner
    app.state.analysis_lock = asyncio.Lock()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=EXPOSED_HEADERS,
    )
    for router in (
        system_router, projects_router, datasets_router, series_router, analysis_router, assistant_router, presets_router, jobs_router,
        render_router, figures_router, simulations_router, chiral_router, publication_router, papers_router, rag_router, storyboard_router, final_router, costs_router, genmedia_router, gpu_router, ai_router,
        cinematic_router, charts_router, simsolvers_router, image3d_router, imageedit_router, vectorimport_router, paperfigure_router,
    ):
        app.include_router(router)
    return app
