"""OpenFOAM 결과 읽기(VTK vtkOpenFOAMReader, pyvista).

- 케이스는 zip 으로 올린다. 풀 때 경로 이동 · 너무 큰 압축(zip 폭탄) · 파일 수를 막는다.
- 값은 셀 값 그대로 읽는다(cell_to_point_creation=False, 점 값으로 보간하지 않음).
- 단위는 필드 파일의 dimensions [kg m s K mol A cd] 지수에서 읽는다. 좌표는 OpenFOAM 규약상 m.
"""

from __future__ import annotations

import re
import shutil
import zipfile
from pathlib import Path, PurePosixPath


from app.lazy import lazy
from app.datasets.issues import DataError

pv = lazy("pyvista")

MAX_FILES = 200_000
MAX_UNPACKED = 8 * 1024**3
MAX_RATIO = 2000
SI = ("kg", "m", "s", "K", "mol", "A", "cd")
DIMENSIONS = re.compile(r"^\s*dimensions\s*\[([^\]]*)\]\s*;", re.M)
MARKER = "case.foam"


def safe_extract(zip_path: Path, target: Path) -> None:
    """zip 풀기(경로 이동 · 폭탄 막기)."""
    if not zipfile.is_zipfile(zip_path):
        raise DataError("foam_not_zip")
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    with zipfile.ZipFile(zip_path) as zf:
        infos = zf.infolist()
        if len(infos) > MAX_FILES:
            raise DataError("foam_too_many_files", count=len(infos), limit=MAX_FILES)
        total = sum(i.file_size for i in infos)
        packed = max(1, sum(i.compress_size for i in infos))
        if total > MAX_UNPACKED or (total > 100 * 1024**2 and total / packed > MAX_RATIO):
            raise DataError("foam_too_large", size=total, limit=MAX_UNPACKED)
        root = target.resolve()
        for info in infos:
            name = PurePosixPath(info.filename.replace("\\", "/"))
            if name.is_absolute() or ".." in name.parts or (name.parts and ":" in name.parts[0]):
                raise DataError("foam_unsafe_path", name=info.filename[:200])
            dest = (target / Path(*name.parts)).resolve() if name.parts else root
            if root not in dest.parents and dest != root:
                raise DataError("foam_unsafe_path", name=info.filename[:200])
            if info.is_dir():
                dest.mkdir(parents=True, exist_ok=True)
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, open(dest, "wb") as out:
                shutil.copyfileobj(src, out)


def find_case(folder: Path) -> Path:
    """constant/polyMesh/points 가 있는 케이스 폴더 하나."""
    found = sorted({p.parent.parent.parent for p in folder.rglob("points*") if p.parent.name == "polyMesh" and p.parent.parent.name == "constant"})
    if not found:
        raise DataError("foam_case_not_found")
    if len(found) > 1:
        raise DataError("foam_multiple_cases", count=len(found))
    case = found[0]
    (case / MARKER).write_text("")
    return case


def open_reader(case: Path) -> pv.OpenFOAMReader:
    """시각 0 도 포함, 셀 값만(점 값으로 보간하지 않음)."""
    reader = pv.OpenFOAMReader(str(case / MARKER))
    reader.skip_zero_time = False
    reader.cell_to_point_creation = False
    return reader


def read_time(reader: pv.OpenFOAMReader, time: float | None) -> pv.UnstructuredGrid:
    """한 시각의 내부 격자(internalMesh)."""
    if time is not None:
        reader.set_active_time_value(time)
    blocks = reader.read()
    mesh = blocks["internalMesh"] if "internalMesh" in blocks.keys() else None
    if mesh is None or mesh.n_points == 0:
        raise DataError("foam_no_mesh")
    return mesh


def unit_from_dimensions(exponents: list[float]) -> str | None:
    """[0 1 -1 0 0 0 0] → 'm s^-1'. 모두 0 이면 '1'(무차원)."""
    if len(exponents) < 7:
        return None
    parts = []
    for symbol, power in zip(SI, exponents[:7]):
        if power == 0:
            continue
        p = int(power) if float(power).is_integer() else power
        parts.append(symbol if p == 1 else f"{symbol}^{p}")
    return " ".join(parts) if parts else "1"


def field_unit(case: Path, time_name: str, field: str) -> str | None:
    """시각 폴더의 필드 파일에서 단위."""
    path = case / time_name / field
    if not path.is_file():
        return None
    head = path.read_bytes()[:4096].decode("latin-1")
    found = DIMENSIONS.search(head)
    if not found:
        return None
    try:
        return unit_from_dimensions([float(v) for v in found.group(1).split()])
    except ValueError:
        return None


def time_folder(case: Path, value: float) -> str | None:
    """시각 값에 맞는 폴더 이름('0.5', '1e-05' 등)."""
    for child in case.iterdir():
        if child.is_dir():
            try:
                if abs(float(child.name) - value) <= 1e-12 * max(1.0, abs(value)):
                    return child.name
            except ValueError:
                continue
    return None
