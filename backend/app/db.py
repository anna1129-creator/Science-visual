from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, Float
from sqlalchemy.dialects import mysql
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.types import TypeDecorator


def utcnow() -> datetime:
    """지금 시각(UTC)."""
    return datetime.now(timezone.utc)


@compiles(Float, "mysql")
def _mysql_double(type_, compiler, **kw):
    """MySQL 의 FLOAT 는 유효 숫자가 7자리라 비용 · 시간이 잘린다. 다른 DB 와 같은 DOUBLE 로."""
    return "DOUBLE"


@compiles(JSON, "mysql")
def _mysql_json(type_, compiler, **kw):
    """MySQL 의 JSON 은 소수 끝자리를 반올림하고 키 순서를 바꾼다. 값을 그대로 지키려고 글자로 저장(JSON 안을 SQL 로 찾는 곳은 없음)."""
    return "LONGTEXT"


class UTCDateTime(TypeDecorator):
    """SQLite · MySQL 에서도 UTC 표시와 마이크로초를 잃지 않는 시각 칸."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def load_dialect_impl(self, dialect):
        """MySQL 의 DATETIME 은 초까지만 남겨서 마이크로초 자리를 지정."""
        return dialect.type_descriptor(mysql.DATETIME(fsp=6) if dialect.name == "mysql" else self.impl)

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
    """모든 테이블의 바탕. MySQL 도 SQLite 처럼 대소문자를 구분하게 한다."""

    __table_args__ = {"mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_0900_bin"}


class Database:
    """엔진과 세션 묶음."""

    def __init__(self, url: str):
        kwargs = {"connect_args": {"timeout": 30}} if url.startswith("sqlite") else {"pool_pre_ping": True, "pool_recycle": 3600}
        self.url = url
        self.engine = create_async_engine(url, **kwargs)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    @property
    def kind(self) -> str:
        """sqlite · mysql · postgresql."""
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
