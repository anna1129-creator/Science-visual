from collections.abc import AsyncIterator

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.jobs.runner import JobRunner
from app.storage.local import LocalStorage


def get_settings(request: Request) -> Settings:
    """앱 설정."""
    return request.app.state.settings


def get_storage(request: Request) -> LocalStorage:
    """파일 저장소."""
    return request.app.state.storage


def get_runner(request: Request) -> JobRunner:
    """작업 실행기."""
    return request.app.state.runner


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    """요청마다 DB 세션 하나."""
    async with request.app.state.db.sessions() as session:
        yield session
