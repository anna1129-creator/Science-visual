"""테스트용 작은 OpenFOAM 케이스(직육면체 격자, ASCII). 실제 OpenFOAM 이 쓰는 polyMesh 형식을 따른다."""

import io
import zipfile
from pathlib import Path

import numpy as np

HEADER = """FoamFile
{{
    version     2.0;
    format      ascii;
    class       {cls};
    location    "{loc}";
    object      {obj};
}}
"""


def _cell(i, j, k, nx, ny):
    return i + nx * (j + ny * k)


def _point(i, j, k, nx, ny):
    return i + (nx + 1) * (j + (ny + 1) * k)


def mesh(nx: int, ny: int, nz: int, size=(1.0, 1.0, 0.1)):
    """점 · 면 · owner · neighbour · 경계(movingWall 은 y 최대, 나머지 fixedWalls, z 두 면은 frontAndBack)."""
    xs, ys, zs = (np.linspace(0, s, n + 1) for s, n in zip(size, (nx, ny, nz)))
    points = [(x, y, z) for z in zs for y in ys for x in xs]
    P = lambda i, j, k: _point(i, j, k, nx, ny)  # noqa: E731
    internal = []
    for k in range(nz):
        for j in range(ny):
            for i in range(nx):
                c = _cell(i, j, k, nx, ny)
                if i + 1 < nx:
                    internal.append((c, _cell(i + 1, j, k, nx, ny), (P(i + 1, j, k), P(i + 1, j + 1, k), P(i + 1, j + 1, k + 1), P(i + 1, j, k + 1))))
                if j + 1 < ny:
                    internal.append((c, _cell(i, j + 1, k, nx, ny), (P(i, j + 1, k), P(i, j + 1, k + 1), P(i + 1, j + 1, k + 1), P(i + 1, j + 1, k))))
                if k + 1 < nz:
                    internal.append((c, _cell(i, j, k + 1, nx, ny), (P(i, j, k + 1), P(i + 1, j, k + 1), P(i + 1, j + 1, k + 1), P(i, j + 1, k + 1))))
    internal.sort(key=lambda f: (f[0], f[1]))
    patches = {"movingWall": [], "fixedWalls": [], "frontAndBack": []}
    for k in range(nz):
        for i in range(nx):
            patches["movingWall"].append((_cell(i, ny - 1, k, nx, ny), (P(i, ny, k), P(i, ny, k + 1), P(i + 1, ny, k + 1), P(i + 1, ny, k))[::-1]))
            patches["fixedWalls"].append((_cell(i, 0, k, nx, ny), (P(i, 0, k), P(i, 0, k + 1), P(i + 1, 0, k + 1), P(i + 1, 0, k))))
        for j in range(ny):
            patches["fixedWalls"].append((_cell(0, j, k, nx, ny), (P(0, j, k), P(0, j + 1, k), P(0, j + 1, k + 1), P(0, j, k + 1))[::-1]))
            patches["fixedWalls"].append((_cell(nx - 1, j, k, nx, ny), (P(nx, j, k), P(nx, j + 1, k), P(nx, j + 1, k + 1), P(nx, j, k + 1))))
    for j in range(ny):
        for i in range(nx):
            patches["frontAndBack"].append((_cell(i, j, 0, nx, ny), (P(i, j, 0), P(i + 1, j, 0), P(i + 1, j + 1, 0), P(i, j + 1, 0))[::-1]))
            patches["frontAndBack"].append((_cell(i, j, nz - 1, nx, ny), (P(i, j, nz), P(i + 1, j, nz), P(i + 1, j + 1, nz), P(i, j + 1, nz))))
    return points, internal, patches


def _list(items) -> str:
    return f"{len(items)}\n(\n" + "\n".join(items) + "\n)\n"


def case_files(nx=4, ny=4, nz=1, times=(0, 0.5)) -> dict[str, str]:
    """파일 이름 → 내용. 시각마다 p(스칼라)와 U(벡터)."""
    points, internal, patches = mesh(nx, ny, nz)
    files = {}
    faces = [f for _, _, f in internal] + [f for p in patches.values() for _, f in p]
    owner = [o for o, _, _ in internal] + [o for p in patches.values() for o, _ in p]
    files["constant/polyMesh/points"] = HEADER.format(cls="vectorField", loc="constant/polyMesh", obj="points") + _list([f"({x:.6g} {y:.6g} {z:.6g})" for x, y, z in points])
    files["constant/polyMesh/faces"] = HEADER.format(cls="faceList", loc="constant/polyMesh", obj="faces") + _list([f"4({' '.join(map(str, f))})" for f in faces])
    files["constant/polyMesh/owner"] = HEADER.format(cls="labelList", loc="constant/polyMesh", obj="owner") + _list([str(o) for o in owner])
    files["constant/polyMesh/neighbour"] = HEADER.format(cls="labelList", loc="constant/polyMesh", obj="neighbour") + _list([str(n) for _, n, _ in internal])
    start = len(internal)
    entries = []
    for name, faces_ in patches.items():
        kind = "empty" if name == "frontAndBack" else "wall"
        entries.append(f"{name}\n{{\n    type {kind};\n    nFaces {len(faces_)};\n    startFace {start};\n}}")
        start += len(faces_)
    files["constant/polyMesh/boundary"] = HEADER.format(cls="polyBoundaryMesh", loc="constant/polyMesh", obj="boundary") + _list(entries)
    files["system/controlDict"] = HEADER.format(cls="dictionary", loc="system", obj="controlDict") + "application icoFoam;\nstartTime 0;\nendTime 0.5;\ndeltaT 0.005;\nwriteControl timeStep;\nwriteInterval 100;\n"
    n = nx * ny * nz
    for t in times:
        name = f"{t:g}"
        p = [f"{(t + 1) * c:.6g}" for c in range(n)]
        u = [f"({t:.6g} {c * 0.01:.6g} 0)" for c in range(n)]
        boundary = "boundaryField\n{\n    movingWall { type zeroGradient; }\n    fixedWalls { type zeroGradient; }\n    frontAndBack { type empty; }\n}\n"
        files[f"{name}/p"] = HEADER.format(cls="volScalarField", loc=name, obj="p") + "dimensions [0 2 -2 0 0 0 0];\ninternalField nonuniform List<scalar> " + _list(p) + ";\n" + boundary
        uboundary = boundary.replace("type zeroGradient;", "type fixedValue; value uniform (0 0 0);")
        files[f"{name}/U"] = HEADER.format(cls="volVectorField", loc=name, obj="U") + "dimensions [0 1 -1 0 0 0 0];\ninternalField nonuniform List<vector> " + _list(u) + ";\n" + uboundary
    return files


def case_zip(root: str = "cavity", **kwargs) -> bytes:
    """케이스를 zip 으로(폴더 하나 아래에)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, text in case_files(**kwargs).items():
            zf.writestr(f"{root}/{name}" if root else name, text)
    return buf.getvalue()


def write_case(path: Path, **kwargs) -> Path:
    for name, text in case_files(**kwargs).items():
        target = path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
    (path / "case.foam").write_text("")
    return path
