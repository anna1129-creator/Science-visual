import os
from dataclasses import dataclass
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEFAULT_ORIGINS = ("http://localhost:3000", "http://127.0.0.1:3000")


def _int(name: str, default: int) -> int:
    """정수 환경변수 읽기."""
    return int(os.getenv(name, str(default)))


@dataclass(frozen=True)
class Settings:
    """서버 설정 한 묶음."""

    database_url: str
    storage_dir: Path
    max_upload_mb: int = 512
    max_display_points: int = 2_000_000
    max_display_triangles: int = 4_000_000
    max_jobs: int = 2
    max_volume_voxels: int = 8_388_608
    cors_origins: tuple[str, ...] = DEFAULT_ORIGINS

    @property
    def max_upload_bytes(self) -> int:
        """업로드 한도(바이트)."""
        return self.max_upload_mb * 1024 * 1024

    @classmethod
    def from_env(cls) -> "Settings":
        """환경변수로 설정 만들기."""
        data_dir = BACKEND_DIR / "data"
        default_db = f"sqlite+aiosqlite:///{(data_dir / 'svs.db').as_posix()}"
        database_url = os.getenv("DATABASE_URL", default_db)
        if database_url == default_db:
            data_dir.mkdir(parents=True, exist_ok=True)
        origins = os.getenv("CORS_ORIGINS", ",".join(DEFAULT_ORIGINS))
        return cls(
            database_url=database_url,
            storage_dir=Path(os.getenv("STORAGE_DIR", str(BACKEND_DIR / "storage"))),
            max_upload_mb=_int("MAX_UPLOAD_MB", 512),
            max_display_points=_int("MAX_DISPLAY_POINTS", 2_000_000),
            max_display_triangles=_int("MAX_DISPLAY_TRIANGLES", 4_000_000),
            max_jobs=_int("MAX_JOBS", 2),
            max_volume_voxels=_int("MAX_VOLUME_VOXELS", 8_388_608),
            cors_origins=tuple(o.strip() for o in origins.split(",") if o.strip()),
        )
