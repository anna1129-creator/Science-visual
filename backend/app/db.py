from datetime import datetime, timezone

from sqlalchemy import DateTime
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.types import TypeDecorator


def utcnow() -> datetime:
    """지금 시각(UTC)."""
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator):
    """SQLite 에서도 UTC 표시를 잃지 않는 시각 칸."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        """저장 전에 UTC 로."""
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("naive datetime")
        return value.astimezone(timezone.utc)

    def process_result_value(self, value, dialect):
        """읽은 뒤 UTC 표시 붙이기."""
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value


class Base(DeclarativeBase):
    """모든 테이블의 바탕."""


class Database:
    """엔진과 세션 묶음."""

    def __init__(self, url: str):
        kwargs = {"connect_args": {"timeout": 30}} if url.startswith("sqlite") else {}
        self.url = url
        self.engine = create_async_engine(url, **kwargs)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    @property
    def kind(self) -> str:
        """sqlite 또는 postgresql."""
        return self.engine.dialect.name

    async def create_all(self) -> None:
        """테이블 만들기."""
        from app import models  # noqa: F401

        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    async def drop_all(self) -> None:
        """테이블 지우기(테스트용)."""
        from app import models  # noqa: F401

        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)

    async def dispose(self) -> None:
        """연결 닫기."""
        await self.engine.dispose()
