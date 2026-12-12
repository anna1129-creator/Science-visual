"""DB 옮기기: 지금 DB 를 다른 DB 로 복사하고, 모든 행을 다시 읽어 값까지 같은지 확인한다.

    python -m app.move_db sqlite+aiosqlite:///data/svs.db "mysql+aiomysql://user:password@localhost:3306/svs?charset=utf8mb4"

원래 DB 는 읽기만 한다. 옮기는 동안에는 SVS 서버를 꺼 둔다."""
import asyncio
import sys

from sqlalchemy import func, inspect, select

import app.costs.models  # noqa: F401
import app.gpu.models  # noqa: F401
import app.models  # noqa: F401
from app.db import Base, Database


async def read(conn, table) -> list[tuple]:
    """한 테이블의 모든 행(기본 키 순서)."""
    rows = await conn.execute(select(table).order_by(*table.primary_key.columns))
    return [tuple(row) for row in rows]


async def move(source_url: str, target_url: str) -> dict[str, int]:
    """모든 테이블을 한 transaction 으로 옮긴다. 하나라도 다르면 되돌리고 오류를 낸다."""
    source, target = Database(source_url), Database(target_url)
    moved = {}
    try:
        await target.create_all()
        async with source.engine.connect() as old, target.engine.begin() as new:
            names = await old.run_sync(lambda conn: inspect(conn).get_table_names())
            unknown = set(names) - set(Base.metadata.tables)
            if unknown:
                raise RuntimeError(f"옮길 방법을 모르는 테이블이 있습니다: {', '.join(sorted(unknown))}")
            for table in Base.metadata.sorted_tables:
                if await new.scalar(select(func.count()).select_from(table)):
                    raise RuntimeError(f"{table.name}: 옮길 곳에 이미 데이터가 있습니다.")
                rows = await read(old, table)
                if rows:
                    columns = [column.name for column in table.columns]
                    await new.execute(table.insert(), [dict(zip(columns, row)) for row in rows])
                if await read(new, table) != rows:
                    raise RuntimeError(f"{table.name}: 옮긴 값이 원래 값과 다릅니다.")
                moved[table.name] = len(rows)
    finally:
        await source.dispose()
        await target.dispose()
    return moved


if __name__ == "__main__":
    result = asyncio.run(move(sys.argv[1], sys.argv[2]))
    for name, count in result.items():
        print(f"{name:18} {count:6}행 일치")
    print(f"{len(result)}개 테이블, {sum(result.values())}행을 옮겼습니다.")
