from datetime import datetime, timezone

import pytest
from sqlalchemy import text

from app.costs.models import CostEntry
from app.db import Database
from app.move_db import move
from app.projects.models import Project

SCENE = {"zoom": -1203.6857232068699, "a": [0.1, None, "é"]}
WHEN = datetime(2026, 12, 12, 8, 30, 15, 123456, tzinfo=timezone.utc)


@pytest.fixture
def source_url(tmp_path):
    return f"sqlite+aiosqlite:///{(tmp_path / 'old.db').as_posix()}"


async def fill(url):
    db = Database(url)
    await db.create_all()
    async with db.sessions() as session:
        session.add(Project(name="실리카 Mould", scene=SCENE, created_at=WHEN))
        session.add(CostEntry(service="llm", amount_usd=0.123456789012, created_at=WHEN))
        await session.commit()
    await db.dispose()


@pytest.mark.asyncio
async def test_move_keeps_every_value(app, settings, source_url):
    """소수 자리 · 마이크로초 · JSON · 한글이 옮긴 뒤에도 같다."""
    await fill(source_url)
    moved = await move(source_url, settings.database_url)
    assert (moved["projects"], moved["cost_entries"]) == (1, 1)
    async with app.state.db.sessions() as session:
        project, entry = await session.get(Project, 1), await session.get(CostEntry, 1)
    assert project.created_at == WHEN
    assert project.scene == SCENE and list(project.scene) == ["zoom", "a"]
    assert entry.amount_usd == 0.123456789012


@pytest.mark.asyncio
async def test_move_refuses_filled_target(app, settings, source_url):
    """옮길 곳에 데이터가 있으면 덮어쓰지 않는다."""
    await fill(source_url)
    await move(source_url, settings.database_url)
    with pytest.raises(RuntimeError, match="이미 데이터"):
        await move(source_url, settings.database_url)


@pytest.mark.asyncio
async def test_move_stops_when_a_table_would_be_left_behind(app, settings, source_url):
    """코드가 모르는 테이블이 원래 DB 에 있으면, 조용히 빼놓지 않고 멈춘다."""
    await fill(source_url)
    db = Database(source_url)
    async with db.engine.begin() as conn:
        await conn.execute(text("CREATE TABLE old_notes (id INTEGER PRIMARY KEY)"))
    await db.dispose()
    with pytest.raises(RuntimeError, match="old_notes"):
        await move(source_url, settings.database_url)
