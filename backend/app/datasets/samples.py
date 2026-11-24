import io
from pathlib import Path

import numpy as np
import pyvista as pv

SAMPLES = {
    "sphere_surface": {
        "filename": "sample_sphere_surface.vtp",
        "formula": "pyvista.Sphere(radius=1, theta_resolution=48, phi_resolution=24); point value height = z",
    },
    "wave_points": {
        "filename": "sample_wave_points.csv",
        "formula": "41x41 grid on [-2,2]^2; f = sin(pi*x/2)*cos(pi*y/2); z = 0.5*f",
    },
    "distance_grid": {
        "filename": "sample_distance_grid.vtu",
        "formula": "11x11x11 voxel grid on [-1,1]^3; point value distance = sqrt(x^2+y^2+z^2); cell value cell_id = index",
    },
}


def _sphere(path: Path) -> None:
    """구 겉면, 높이 = z."""
    mesh = pv.Sphere(radius=1.0, theta_resolution=48, phi_resolution=24)
    mesh.point_data["height"] = np.asarray(mesh.points)[:, 2].copy()
    mesh.save(str(path))


def _distance(path: Path) -> None:
    """정육면체 격자, 원점까지 거리."""
    grid = pv.ImageData(dimensions=(11, 11, 11), spacing=(0.2, 0.2, 0.2), origin=(-1.0, -1.0, -1.0))
    mesh = grid.cast_to_unstructured_grid()
    points = np.asarray(mesh.points)
    mesh.point_data["distance"] = np.sqrt((points**2).sum(axis=1))
    mesh.cell_data["cell_id"] = np.arange(mesh.n_cells, dtype=np.int64)
    mesh.save(str(path))


def wave_csv() -> bytes:
    """해석식으로 만든 점 구름 CSV."""
    axis = np.linspace(-2.0, 2.0, 41)
    x, y = np.meshgrid(axis, axis)
    f = np.sin(np.pi * x / 2) * np.cos(np.pi * y / 2)
    z = 0.5 * f
    out = io.StringIO()
    out.write("x,y,z,f\n")
    for row in zip(x.ravel(), y.ravel(), z.ravel(), f.ravel()):
        out.write(",".join(f"{v:.12g}" for v in row) + "\n")
    return out.getvalue().encode("utf-8")


def build(name: str, tmp: Path) -> bytes:
    """견본 파일 내용. tmp 는 pyvista 가 쓸 임시 경로."""
    if name == "wave_points":
        return wave_csv()
    target = tmp.with_suffix(Path(SAMPLES[name]["filename"]).suffix)
    try:
        (_sphere if name == "sphere_surface" else _distance)(target)
        return target.read_bytes()
    finally:
        target.unlink(missing_ok=True)
