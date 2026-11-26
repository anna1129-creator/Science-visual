import numpy
import rdkit
import pyvista
import vtk
from fastapi import APIRouter, Depends, Request

from app import APP_VERSION
from app.config import Settings
from app.datasets.formats import FORMATS
from app.datasets.samples import SAMPLES
from app.deps import get_settings
from app.render.router import tool_versions
from app.simulations.router import cached_engine

router = APIRouter(tags=["system"])

FEATURES = {
    "dashboard": {"implemented": True, "phase": 1},
    "project_library": {"implemented": True, "phase": 1},
    "data_visualization_studio": {"implemented": True, "phase": 1},
    "scientific_simulation_lab": {"implemented": True, "phase": 2},
    "molecular_visualization_studio": {"implemented": False, "phase": None},
    "medical_biological_visualization": {"implemented": False, "phase": None},
    "animation_studio": {"implemented": True, "phase": 4},
    "publication_figure_studio": {"implemented": True, "phase": 5},
    "render_queue": {"implemented": True, "phase": 4},
    "node_editor": {"implemented": True, "phase": 3},
    "command_assistant": {"implemented": True, "phase": 3},
    "ai_assistant": {"implemented": True, "phase": 6},  # 논문 읽기 · 요약 · 내레이션 · 정확성 검토 (Gemini 또는 Claude)
    "presets": {"implemented": True, "phase": 3},
    "undo_redo": {"implemented": True, "phase": 3},
    "scalar_field": {"implemented": True, "phase": 2},
    "vector_field": {"implemented": True, "phase": 2},
    "streamlines": {"implemented": True, "phase": 2},
    "volume_rendering": {"implemented": True, "phase": 2},
    "time_series": {"implemented": True, "phase": 2},
    "particle_tracing": {"implemented": False, "phase": 4},
    "vorticity": {"implemented": False, "phase": None},
    "molecule_chirality": {"implemented": True, "phase": None},
}
ANALYSES = [
    {"kind": "threshold", "needs": "vtk"},
    {"kind": "contour", "needs": "vtk_point_scalar"},
    {"kind": "slice", "needs": "vtk"},
    {"kind": "streamlines", "needs": "vtk_point_vector"},
    {"kind": "glyphs", "needs": "vtk_vector"},
    {"kind": "volume", "needs": "vti"},
    {"kind": "surface", "needs": "vtk"},
]
PROCESSING = ["threshold", "calculator", "resample", "cell_to_point"]


@router.get("/health")
async def health(request: Request):
    """서버 · DB · 저장소 · 작업 실행기 상태."""
    state = request.app.state
    return {
        "status": "ok",
        "version": APP_VERSION,
        "database": state.db.kind,
        "storage": state.storage.kind,
        "job_runner": state.runner.kind,
        "running_jobs": state.runner.running(),
        "libraries": {"vtk": vtk.vtkVersion.GetVTKVersion(), "pyvista": pyvista.__version__, "numpy": numpy.__version__, "rdkit": rdkit.__version__},
    }


@router.get("/capabilities")
async def capabilities(settings: Settings = Depends(get_settings)):
    """실제로 되는 것만 implemented=True."""
    return {
        "formats": list(FORMATS),
        "features": FEATURES,
        "samples": [{"name": name, **info} for name, info in SAMPLES.items()],
        "analyses": ANALYSES,
        "processing": PROCESSING,
        "assistant": {"planner": "rules", "external_requests": False},
        "render": {
            **(await tool_versions(settings)),
            "engine": "cycles",
            "engines": ["cycles", "eevee"],
            "device": "auto",
            "devices": ["auto", "cpu", "cuda", "optix"],
            "targets": ["local", "cloud_package"],
            "outputs": ["mp4", "png", "tiff"],
        },
        "simulation": {**cached_engine(), "cases": ["cavity"]},  # WSL 검사를 기다리지 않음(화면이 멈추지 않게)
        "limits": {
            "max_upload_mb": settings.max_upload_mb,
            "max_display_points": settings.max_display_points,
            "max_display_triangles": settings.max_display_triangles,
            "max_volume_voxels": settings.max_volume_voxels,
        },
    }
