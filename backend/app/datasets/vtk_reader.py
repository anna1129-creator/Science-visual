from __future__ import annotations

import re
import threading
import warnings
from pathlib import Path

import numpy as np

from app.lazy import lazy
from app.datasets.issues import DataError

pv = lazy("pyvista")
vtk = lazy("vtk")  # 처음 불러올 때 VTK 경고를 끔(app/lazy.py)


_LOCK = threading.Lock()
HEAD_BYTES = 2048
LEGACY_MAGIC = b"# vtk DataFile Version"
XML_TYPE = re.compile(rb"<VTKFile[^>]*?\btype\s*=\s*[\"'](\w+)[\"']")
XML_TYPES = {"vtu": "UnstructuredGrid", "vtp": "PolyData", "vti": "ImageData"}
MESSAGE_LIMIT = 300


def check_header(path: Path, ext: str) -> None:
    """파일 머리로 형식이 맞는지 먼저 확인."""
    with open(path, "rb") as f:
        head = f.read(HEAD_BYTES)
    if ext == "vtk":
        if not head.lstrip().startswith(LEGACY_MAGIC):
            raise DataError("vtk_bad_header", ext=ext)
        return
    match = XML_TYPE.search(head)
    if match is None:
        raise DataError("vtk_bad_header", ext=ext)
    declared = match.group(1).decode("ascii", "replace")
    if declared != XML_TYPES[ext]:
        raise DataError("vtk_type_mismatch", declared=declared, expected=XML_TYPES[ext])


def parse_messages(text: str) -> list[tuple[str, str]]:
    """VTK 출력창 글 → (error | warning, 마지막 줄)."""
    messages = []
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if not lines:
            continue
        kind = "error" if lines[0].upper().startswith("ERROR") else "warning"
        message = lines[-1]
        if "error" in message.lower():
            kind = "error"
        messages.append((kind, message[:MESSAGE_LIMIT]))
    return messages


def read_mesh(path: Path, ext: str) -> tuple[pv.DataSet, list[str]]:
    """파일 읽기. VTK 가 오류를 말하면 실패, 경고는 돌려준다.

    원본은 확장자 없이 해시 이름으로 두므로 ext 로 읽는 방법을 정한다.
    pyvista 는 legacy 파일이 잘렸을 때 경고만 내고 빈 메모리 값을 돌려주므로
    VTK 출력창 글을 직접 받아 본다. 출력창은 전역이라 한 번에 하나만 읽는다.
    """
    failure = None
    mesh = None
    with _LOCK:
        window = vtk.vtkStringOutputWindow()
        previous = vtk.vtkOutputWindow.GetInstance()
        vtk.vtkOutputWindow.SetInstance(window)
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                try:
                    mesh = pv.read(str(path), force_ext=f".{ext}")
                except Exception as exc:
                    failure = exc
        finally:
            vtk.vtkOutputWindow.SetInstance(previous)
        messages = parse_messages(window.GetOutput())
    errors = [m for kind, m in messages if kind == "error"]
    if failure is not None or errors:
        reason = errors[0] if errors else f"{type(failure).__name__}: {failure}"
        raise DataError("vtk_read_error", message=reason[:MESSAGE_LIMIT])
    if isinstance(mesh, pv.MultiBlock):
        raise DataError("vtk_multiblock_unsupported")
    if not isinstance(mesh, pv.DataSet):
        raise DataError("vtk_read_error", message=type(mesh).__name__)
    return mesh, [m for kind, m in messages if kind == "warning"]


def cell_types(mesh: pv.DataSet) -> dict[str, int]:
    """셀 종류별 개수."""
    if isinstance(mesh, pv.PolyData):
        counts = {
            "verts": mesh.GetNumberOfVerts(),
            "lines": mesh.GetNumberOfLines(),
            "polys": mesh.GetNumberOfPolys(),
            "strips": mesh.GetNumberOfStrips(),
        }
        return {k: int(v) for k, v in counts.items() if v}
    if mesh.n_cells == 0:
        return {}
    if isinstance(mesh, pv.UnstructuredGrid):
        values, counts = np.unique(np.asarray(mesh.celltypes), return_counts=True)
        return {_cell_name(int(v)): int(c) for v, c in zip(values, counts)}
    return {_cell_name(int(mesh.GetCellType(0))): int(mesh.n_cells)}


def _cell_name(value: int) -> str:
    """VTK 셀 번호 → 이름."""
    try:
        return pv.CellType(value).name
    except ValueError:
        return str(value)


def has_faces(mesh: pv.PolyData) -> bool:
    """면이 있는지."""
    return mesh.GetNumberOfPolys() + mesh.GetNumberOfStrips() > 0


def surface(mesh: pv.DataSet) -> pv.PolyData:
    """겉면만 꺼내기. 비선형 셀도 나누지 않아 값 보간이 없다."""
    if isinstance(mesh, pv.PolyData):
        return mesh
    return mesh.extract_surface(pass_pointid=False, pass_cellid=False, nonlinear_subdivision=0)


def faces_only(poly: pv.PolyData) -> pv.PolyData:
    """점 · 선 셀을 빼고 면(polys · strips)만 남긴다.

    vtkTriangleFilter 는 PassLinesOff 여도 2점 선을 남기고 그 셀 값에
    빈 메모리 값을 넣어서, 필터 전에 직접 골라낸다.
    셀 값 순서는 verts → lines → polys → strips.
    """
    faces = vtk.vtkPolyData()
    faces.SetPoints(poly.GetPoints())
    faces.SetPolys(poly.GetPolys())
    faces.SetStrips(poly.GetStrips())
    faces.GetPointData().ShallowCopy(poly.GetPointData())
    out = pv.wrap(faces)
    start = poly.GetNumberOfVerts() + poly.GetNumberOfLines()
    for name in poly.cell_data.keys():
        out.cell_data[name] = np.asarray(poly.cell_data[name])[start:]
    return out


def triangles(poly: pv.PolyData) -> pv.PolyData:
    """면을 삼각형으로. 셀 값은 나뉜 삼각형에 그대로 복사."""
    triangle_filter = vtk.vtkTriangleFilter()
    triangle_filter.SetInputData(faces_only(poly))
    triangle_filter.Update()
    tri = pv.wrap(triangle_filter.GetOutput())
    if tri.GetNumberOfVerts() or tri.GetNumberOfLines() or tri.GetNumberOfStrips():
        raise DataError("display_triangulation_failed")
    return tri


def time_value(mesh: pv.DataSet) -> tuple[str, float] | None:
    """field data 의 TimeValue · TIME."""
    for name in mesh.field_data.keys():
        if name.lower() in ("timevalue", "time"):
            values = np.asarray(mesh.field_data[name]).ravel()
            if values.dtype.kind in "biuf" and values.size:
                return name, float(values[0])
    return None
