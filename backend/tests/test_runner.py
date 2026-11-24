import threading

import pytest
from sqlalchemy import select

from app.jobs.models import Job
from app.jobs.runner import Hooks, JobError, Step, fail_unfinished


class Recorder:
    """훅이 불린 순서 기록."""

    def __init__(self):
        self.calls = []

    def hooks(self) -> Hooks:
        """기록하는 훅."""

        async def ok(state):
            self.calls.append(("success", dict(state)))

        async def bad(state, error):
            self.calls.append(("failure", error))

        async def cancel(state):
            self.calls.append(("cancel", None))

        return Hooks(ok, bad, cancel)


async def run_job(app, steps, state=None) -> tuple[Job, Recorder]:
    """작업 하나 끝까지 돌리기."""
    runner = app.state.runner
    rec = Recorder()
    async with app.state.db.sessions() as session:
        job = await runner.create(session, "test", steps)
        await session.commit()
    runner.start(job.id, steps, state if state is not None else {}, rec.hooks())
    await runner.drain()
    async with app.state.db.sessions() as session:
        return await session.get(Job, job.id), rec


def put(key, value):
    """state 에 값 넣는 단계."""

    def run(state):
        state[key] = value

    return run


@pytest.mark.asyncio
async def test_success_runs_steps_in_order(app):
    job, rec = await run_job(app, [Step("a", put("a", 1)), Step("b", put("b", 2))])
    assert job.status == "succeeded"
    assert job.progress == 1.0
    assert job.steps == ["a", "b"]
    assert job.started_at is not None and job.finished_at is not None
    assert rec.calls[0][0] == "success"
    assert rec.calls[0][1] == {"a": 1, "b": 2}
    assert any("step a finished" in line for line in job.log)


@pytest.mark.asyncio
async def test_job_error_fails_with_code(app):
    def boom(state):
        raise JobError("bad_thing", where="b")

    job, rec = await run_job(app, [Step("a", put("a", 1)), Step("b", boom), Step("c", put("c", 3))])
    assert job.status == "failed"
    assert job.error == {"code": "bad_thing", "params": {"where": "b"}}
    assert job.progress == pytest.approx(1 / 3)
    assert rec.calls == [("failure", {"code": "bad_thing", "params": {"where": "b"}})]


@pytest.mark.asyncio
async def test_crash_is_internal_error(app):
    def crash(state):
        raise ZeroDivisionError("x")

    job, _ = await run_job(app, [Step("a", crash)])
    assert job.status == "failed"
    assert job.error == {"code": "internal_error", "params": {"type": "ZeroDivisionError"}}
    assert any("ZeroDivisionError" in line for line in job.log)


@pytest.mark.asyncio
async def test_failure_hook_crash_still_closes_job(app):
    runner = app.state.runner

    async def ok(state):
        raise AssertionError("not called")

    async def broken(state, error):
        raise RuntimeError("hook broke")

    async def cancel(state):
        pass

    def boom(state):
        raise JobError("x")

    async with app.state.db.sessions() as session:
        job = await runner.create(session, "test", [Step("a", boom)])
        await session.commit()
    runner.start(job.id, [Step("a", boom)], {}, Hooks(ok, broken, cancel))
    await runner.drain()
    async with app.state.db.sessions() as session:
        assert (await session.get(Job, job.id)).status == "failed"


@pytest.mark.asyncio
async def test_cancel_between_steps(app):
    runner = app.state.runner
    rec = Recorder()
    gate = threading.Event()
    entered = threading.Event()

    def wait(state):
        entered.set()
        gate.wait(5)

    steps = [Step("a", wait), Step("b", put("b", 2))]
    async with app.state.db.sessions() as session:
        job = await runner.create(session, "test", steps)
        await session.commit()
    runner.start(job.id, steps, {}, rec.hooks())
    import asyncio

    while not entered.is_set():
        await asyncio.sleep(0.01)
    async with app.state.db.sessions() as session:
        row = await session.get(Job, job.id)
        row.cancel_requested = True
        await session.commit()
    gate.set()
    await runner.drain()
    async with app.state.db.sessions() as session:
        row = await session.get(Job, job.id)
    assert row.status == "cancelled"
    assert rec.calls == [("cancel", None)]
    assert row.progress == 0.5


@pytest.mark.asyncio
async def test_fail_unfinished(app):
    async with app.state.db.sessions() as session:
        session.add_all([Job(kind="a", status="running"), Job(kind="b", status="queued"), Job(kind="c", status="succeeded")])
        await session.commit()
        assert await fail_unfinished(session) == 2
        await session.commit()
        rows = list(await session.scalars(select(Job).order_by(Job.id)))
    assert [r.status for r in rows] == ["failed", "failed", "succeeded"]
    assert rows[0].error["code"] == "server_restarted"
