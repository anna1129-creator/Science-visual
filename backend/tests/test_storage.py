import hashlib
import io
import os
import stat

import pytest

from app.storage.local import HashMismatch, LocalStorage, TooLarge, check_sha


@pytest.fixture
def storage(tmp_path) -> LocalStorage:
    """빈 저장소."""
    return LocalStorage(tmp_path / "store")


def tmp_files(storage: LocalStorage) -> list:
    """남은 임시 파일."""
    return list((storage.root / "tmp").iterdir())


def test_save_bytes_hash_and_size(storage):
    sha, size = storage.save_bytes(b"hello")
    assert sha == hashlib.sha256(b"hello").hexdigest()
    assert size == 5
    assert storage.original_path(sha).read_bytes() == b"hello"


def test_original_is_read_only(storage):
    sha, _ = storage.save_bytes(b"data")
    mode = os.stat(storage.original_path(sha)).st_mode
    assert not mode & stat.S_IWRITE
    with pytest.raises(PermissionError):
        open(storage.original_path(sha), "wb")


def test_same_content_stored_once(storage):
    first, _ = storage.save_bytes(b"same")
    second, _ = storage.save_bytes(b"same")
    assert first == second
    assert len(list((storage.root / "originals").rglob("*"))) == 2
    assert tmp_files(storage) == []


def test_verify(storage):
    sha, _ = storage.save_bytes(b"abc")
    assert storage.verify(sha)


def test_verify_detects_change(storage):
    sha, _ = storage.save_bytes(b"abc")
    path = storage.original_path(sha)
    os.chmod(path, stat.S_IREAD | stat.S_IWRITE)
    path.write_bytes(b"tampered")
    assert not storage.verify(sha)


def test_delete_original(storage):
    sha, _ = storage.save_bytes(b"bye")
    storage.delete_original(sha)
    assert not storage.has_original(sha)
    storage.delete_original(sha)


def test_save_stream_expected_hash(storage):
    data = b"x" * 3000
    sha, size = storage.save_stream(io.BytesIO(data), 10_000, expected=hashlib.sha256(data).hexdigest())
    assert size == 3000
    assert storage.has_original(sha)


def test_save_stream_wrong_hash_leaves_nothing(storage):
    with pytest.raises(HashMismatch):
        storage.save_stream(io.BytesIO(b"abc"), 100, expected="0" * 64)
    assert tmp_files(storage) == []
    assert list((storage.root / "originals").rglob("*")) == []


def test_save_stream_too_large_leaves_nothing(storage):
    with pytest.raises(TooLarge):
        storage.save_stream(io.BytesIO(b"x" * 101), 100)
    assert tmp_files(storage) == []


@pytest.mark.parametrize("bad", ["../../etc/passwd", "ABC", "0" * 63, "g" * 64])
def test_check_sha_rejects_paths(bad):
    with pytest.raises(ValueError):
        check_sha(bad)


def test_derived_copy_and_delete(storage):
    storage.display_path(1).write_bytes(b"npz")
    storage.copy_derived(1, 2)
    assert storage.display_path(2).read_bytes() == b"npz"
    storage.delete_derived(1)
    assert not (storage.root / "derived" / "1").exists()
    assert storage.display_path(2).exists()


def test_copy_derived_without_source(storage):
    storage.copy_derived(5, 6)
    assert not (storage.root / "derived" / "6" / "display.npz").exists()
