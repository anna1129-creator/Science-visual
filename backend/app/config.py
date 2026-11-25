import os
from dataclasses import dataclass
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEFAULT_ORIGINS = ("http://localhost:3000", "http://127.0.0.1:3000")


def load_env_file(path: Path) -> None:
    """backend/.env 의 KEY=VALUE 줄을 환경변수로(이미 있는 값은 그대로). 비밀 값(API 키)은 이 파일에만 두고 저장소에 올리지 않는다."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key and value and key not in os.environ:  # 빈 값(예시 파일 그대로)은 넣지 않아 기본값이 쓰이게
            os.environ[key] = value


def _int(name: str, default: int) -> int:
    """정수 환경변수 읽기."""
    return int(os.getenv(name, str(default)))


def find_blender() -> str | None:
    """BLENDER_PATH, 없으면 저장소 tools/ 아래 압축을 푼 Blender. 못 찾으면 None(렌더는 '설치 안 됨')."""
    configured = os.getenv("BLENDER_PATH")
    if configured:
        return configured if Path(configured).is_file() else None
    found = sorted((BACKEND_DIR.parent / "tools").glob("blender-*/blender.exe")) + sorted((BACKEND_DIR.parent / "tools").glob("blender-*/blender"))
    return str(found[-1]) if found else None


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
    blender_path: str | None = None
    max_render_frames: int = 18_000
    max_render_triangles: int = 20_000_000
    paper_model: str = "claude-opus-5-5"

    @property
    def max_upload_bytes(self) -> int:
        """업로드 한도(바이트)."""
        return self.max_upload_mb * 1024 * 1024

    @classmethod
    def from_env(cls) -> "Settings":
        """환경변수로 설정 만들기."""
        load_env_file(BACKEND_DIR / ".env")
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
            blender_path=find_blender(),
            max_render_frames=_int("MAX_RENDER_FRAMES", 18_000),
            max_render_triangles=_int("MAX_RENDER_TRIANGLES", 20_000_000),
            paper_model=os.getenv("SVS_PAPER_MODEL", "claude-opus-5-5"),
        )
