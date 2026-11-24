import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import Database, utcnow
from app.jobs.models import TERMINAL, Job

logger = logging.getLogger(__name__)
LOG_LIMIT = 200
MESSAGE_LIMIT = 500


class JobError(Exception):
    """사용자에게 코드로 보여 줄 작업 오류."""

    def __init__(self, code: str, **params):
        super().__init__(code)
        self.code = code
        self.params = params


class JobCancelled(Exception):
    """단계 안에서 취소 요청을 보고 멈췄다(긴 단계용)."""


@dataclass(frozen=True)
class Step:
    """작업의 한 단계. run 은 스레드에서 돈다."""

    key: str
    run: Callable[[dict], None]


@dataclass(frozen=True)
class Hooks:
    """작업이 끝났을 때 결과를 DB 에 쓰는 함수들."""

    on_success: Callable[[dict], Awaitable[None]]
    on_failure: Callable[[dict, dict], Awaitable[None]]
    on_cancel: Callable[[dict], Awaitable[None]]


class JobRunner:
    """서버 안에서 작업을 돌린다. 나중에 Celery 로 바꿀 자리."""

    kind = "in-process"

    def __init__(self, db: Database, max_jobs: int):
        self.db = db
        self._limit = asyncio.Semaphore(max_jobs)
        self._tasks: dict[int, asyncio.Task] = {}

    async def create(self, session: AsyncSession, kind: str, steps: list[Step], **ids) -> Job:
        """작업 줄 만들기(커밋은 부르는 쪽)."""
        job = Job(kind=kind, steps=[s.key for s in steps], log=[], **ids)
        session.add(job)
        await session.flush()
        return job

    def start(self, job_id: int, steps: list[Step], state: dict, hooks: Hooks) -> None:
        """커밋된 작업을 뒤에서 시작."""
        task = asyncio.create_task(self._run(job_id, steps, state, hooks))
        self._tasks[job_id] = task
        task.add_done_callback(lambda _t: self._tasks.pop(job_id, None))

    def running(self) -> int:
        """돌고 있는 작업 수."""
        return len(self._tasks)

    async def drain(self) -> None:
        """모든 작업이 끝날 때까지 기다리기."""
        while self._tasks:
            await asyncio.gather(*list(self._tasks.values()), return_exceptions=True)

    async def _patch(self, job_id: int, line: str | None = None, **fields) -> None:
        """작업 줄 고치기."""
        async with self.db.sessions() as session:
            job = await session.get(Job, job_id)
            if job is None:
                return
            for name, value in fields.items():
                setattr(job, name, value)
            if line:
                job.log = (job.log + [f"{utcnow().isoformat()} {line}"])[-LOG_LIMIT:]
            await session.commit()

    async def _cancel_requested(self, job_id: int) -> bool:
        """취소 요청이 왔는지(작업 줄이 없어져도 취소)."""
        async with self.db.sessions() as session:
            job = await session.get(Job, job_id)
            return job is None or job.cancel_requested

    async def _run(self, job_id: int, steps: list[Step], state: dict, hooks: Hooks) -> None:
        """단계를 차례로 돌리고 단계 사이에서 취소를 본다."""
        try:
            async with self._limit:
                await self._patch(job_id, "start", status="running", started_at=utcnow())
                for index, step in enumerate(steps):
                    if await self._cancel_requested(job_id):
                        await hooks.on_cancel(state)
                        await self._patch(job_id, "cancelled", status="cancelled", finished_at=utcnow())
                        return
                    await self._patch(job_id, f"step {step.key} started", step=step.key)
                    self._attach(job_id, state, index, len(steps))
                    try:
                        await asyncio.to_thread(step.run, state)
                    finally:
                        state.pop("progress", None)
                        state.pop("cancelled", None)
                    await self._patch(job_id, f"step {step.key} finished", progress=(index + 1) / len(steps))
                await hooks.on_success(state)
                await self._patch(job_id, "succeeded", status="succeeded", step=None, finished_at=utcnow())
        except JobCancelled:
            await hooks.on_cancel(state)
            await self._patch(job_id, "cancelled during step", status="cancelled", finished_at=utcnow())
        except JobError as exc:
            await self._fail(job_id, state, hooks, {"code": exc.code, "params": exc.params}, f"failed {exc.code}")
        except Exception as exc:
            logger.exception("job %s crashed", job_id)
            error = {"code": "internal_error", "params": {"type": type(exc).__name__}}
            await self._fail(job_id, state, hooks, error, f"internal error {type(exc).__name__}: {str(exc)[:MESSAGE_LIMIT]}")

    def _attach(self, job_id: int, state: dict, index: int, total: int) -> None:
        """긴 단계가 스레드 안에서 진행률을 올리고 취소를 볼 수 있게 함수 두 개를 넣는다.

        state["progress"](0~1, 글) 은 이 단계 안의 진행 정도, state["cancelled"]() 는 취소 요청 여부.
        """
        loop = asyncio.get_running_loop()

        def progress(fraction: float, line: str | None = None) -> None:
            """단계 안 진행률."""
            value = (index + min(max(fraction, 0.0), 1.0)) / total
            asyncio.run_coroutine_threadsafe(self._patch(job_id, line, progress=value), loop).result(timeout=30)

        def cancelled() -> bool:
            """취소 요청이 왔는지."""
            return asyncio.run_coroutine_threadsafe(self._cancel_requested(job_id), loop).result(timeout=30)

        state["progress"] = progress
        state["cancelled"] = cancelled

    async def _fail(self, job_id: int, state: dict, hooks: Hooks, error: dict, line: str) -> None:
        """실패 기록. 기록 중 오류가 나도 작업은 실패로 닫는다."""
        try:
            await hooks.on_failure(state, error)
        except Exception:
            logger.exception("failure hook crashed for job %s", job_id)
        await self._patch(job_id, line, status="failed", error=error, finished_at=utcnow())


async def request_cancel(session: AsyncSession, job: Job) -> None:
    """취소 요청 표시. 실제 멈춤은 다음 단계 전에."""
    job.cancel_requested = True
    job.log = (job.log + [f"{utcnow().isoformat()} cancel requested"])[-LOG_LIMIT:]


async def fail_unfinished(session: AsyncSession) -> int:
    """서버가 다시 켜지면 끝나지 못한 작업을 실패로 닫기."""
    result = await session.execute(
        update(Job)
        .where(Job.status.not_in(TERMINAL))
        .values(status="failed", error={"code": "server_restarted", "params": {}}, finished_at=utcnow())
    )
    return result.rowcount or 0


async def active_jobs(session: AsyncSession, dataset_id: int) -> list[Job]:
    """이 데이터의 끝나지 않은 작업."""
    rows = await session.scalars(select(Job).where(Job.dataset_id == dataset_id, Job.status.not_in(TERMINAL)))
    return list(rows)
