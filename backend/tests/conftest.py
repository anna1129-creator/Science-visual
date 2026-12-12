import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx  # noqa: E402
import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402


@pytest.fixture(autouse=True)
def _llm_provider(monkeypatch):
    """컴퓨터의 키 설정과 상관없이 기본은 Claude 갈래(Gemini 시험은 직접 바꿈)."""
    monkeypatch.setenv("SVS_LLM_PROVIDER", "anthropic")


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """테스트마다 새 DB · 저장소. TEST_DATABASE_URL 이 있으면 MySQL 이나 PostgreSQL."""
    url = os.getenv("TEST_DATABASE_URL") or f"sqlite+aiosqlite:///{(tmp_path / 'test.db').as_posix()}"
    return Settings(
        database_url=url,
        storage_dir=tmp_path / "storage",
        max_upload_mb=5,
        max_display_points=1000,
        max_display_triangles=100_000,
        max_jobs=2,
    )


@pytest_asyncio.fixture
async def app(settings: Settings):
    """테이블을 새로 만든 앱."""
    application = create_app(settings)
    db = application.state.db
    await db.drop_all()
    await db.create_all()
    yield application
    await application.state.runner.drain()
    await db.dispose()


@pytest_asyncio.fixture
async def client(app):
    """앱에 바로 붙는 HTTP 클라이언트."""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        yield http
