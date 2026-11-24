import hashlib
import os
import re
import shutil
import stat
import uuid
from pathlib import Path
from typing import BinaryIO

from fastapi import UploadFile

CHUNK = 1024 * 1024
SHA256 = re.compile(r"^[0-9a-f]{64}$")


class TooLarge(Exception):
    """업로드 한도 초과."""


class HashMismatch(Exception):
    """적힌 해시와 내용이 다름."""


def check_sha(sha256: str) -> str:
    """해시 모양 검사(경로 조작 막기)."""
    if not SHA256.match(sha256):
        raise ValueError("invalid sha256")
    return sha256


class LocalStorage:
    """원본 · 파생 파일을 로컬 폴더에 둔다. S3 호환 저장소로 바꿀 자리."""

    kind = "local"

    def __init__(self, root: Path):
        self.root = Path(root)
        for name in ("originals", "derived", "tmp"):
            (self.root / name).mkdir(parents=True, exist_ok=True)

    def original_path(self, sha256: str) -> Path:
        """원본 파일 위치."""
        check_sha(sha256)
        return self.root / "originals" / sha256[:2] / sha256

    def has_original(self, sha256: str) -> bool:
        """원본이 있는지."""
        return self.original_path(sha256).is_file()

    def _tmp(self) -> Path:
        """임시 파일 경로."""
        return self.root / "tmp" / uuid.uuid4().hex

    def _commit(self, tmp: Path, sha256: str) -> None:
        """임시 파일을 읽기 전용 원본으로."""
        dest = self.original_path(sha256)
        if dest.exists():
            tmp.unlink()
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        os.replace(tmp, dest)
        os.chmod(dest, stat.S_IREAD)

    def _write_stream(self, chunks, max_bytes: int, expected: str | None = None) -> tuple[str, int]:
        """조각을 받아 해시 · 크기 확인 뒤 저장."""
        tmp = self._tmp()
        digest = hashlib.sha256()
        size = 0
        try:
            with open(tmp, "wb") as out:
                for chunk in chunks:
                    size += len(chunk)
                    if size > max_bytes:
                        raise TooLarge()
                    digest.update(chunk)
                    out.write(chunk)
            sha256 = digest.hexdigest()
            if expected is not None and sha256 != expected:
                raise HashMismatch()
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        self._commit(tmp, sha256)
        return sha256, size

    async def save_upload(self, upload: UploadFile, max_bytes: int) -> tuple[str, int]:
        """업로드 파일 저장. (해시, 크기)."""
        tmp = self._tmp()
        digest = hashlib.sha256()
        size = 0
        try:
            with open(tmp, "wb") as out:
                while chunk := await upload.read(CHUNK):
                    size += len(chunk)
                    if size > max_bytes:
                        raise TooLarge()
                    digest.update(chunk)
                    out.write(chunk)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        sha256 = digest.hexdigest()
        self._commit(tmp, sha256)
        return sha256, size

    def save_bytes(self, data: bytes) -> tuple[str, int]:
        """바이트를 원본으로 저장."""
        return self._write_stream([data], max_bytes=len(data))

    def save_stream(self, stream: BinaryIO, max_bytes: int, expected: str | None = None) -> tuple[str, int]:
        """파일 객체를 원본으로 저장. expected 와 해시가 다르면 거부."""
        return self._write_stream(iter(lambda: stream.read(CHUNK), b""), max_bytes, expected)

    def verify(self, sha256: str) -> bool:
        """원본이 그대로인지 해시로 확인."""
        digest = hashlib.sha256()
        with open(self.original_path(sha256), "rb") as f:
            for chunk in iter(lambda: f.read(CHUNK), b""):
                digest.update(chunk)
        return digest.hexdigest() == sha256

    def delete_original(self, sha256: str) -> None:
        """원본 지우기(더 쓰는 곳이 없을 때만 부를 것)."""
        path = self.original_path(sha256)
        if path.exists():
            os.chmod(path, stat.S_IREAD | stat.S_IWRITE)
            path.unlink()

    def derived_dir(self, dataset_id: int) -> Path:
        """파생 파일 폴더."""
        path = self.root / "derived" / str(int(dataset_id))
        path.mkdir(parents=True, exist_ok=True)
        return path

    def display_path(self, dataset_id: int) -> Path:
        """화면 표시용 파생 파일."""
        return self.derived_dir(dataset_id) / "display.npz"

    def delete_derived(self, dataset_id: int) -> None:
        """파생 파일 지우기."""
        shutil.rmtree(self.root / "derived" / str(int(dataset_id)), ignore_errors=True)

    def copy_derived(self, source_id: int, target_id: int) -> None:
        """표시 파일만 복사(계산 결과는 새 데이터에서 다시 계산)."""
        source = self.root / "derived" / str(int(source_id))
        if not source.is_dir():
            return
        target = self.derived_dir(target_id)
        for file in source.glob("display*.npz"):
            shutil.copy2(file, target / file.name)

    def analysis_path(self, dataset_id: int, derivation_id: int) -> Path:
        """계산 결과 파일."""
        return self.derived_dir(dataset_id) / f"analysis_{int(derivation_id)}.npz"

    def render_dir(self, render_id: int) -> Path:
        """렌더 결과 폴더(꾸러미 · 프레임 · 영상)."""
        path = self.root / "renders" / str(int(render_id))
        path.mkdir(parents=True, exist_ok=True)
        return path

    def delete_render(self, render_id: int) -> None:
        """렌더 결과 지우기."""
        shutil.rmtree(self.root / "renders" / str(int(render_id)), ignore_errors=True)

    def temp_path(self, suffix: str = "") -> Path:
        """쓰고 지울 임시 경로."""
        return self.root / "tmp" / (uuid.uuid4().hex + suffix)
