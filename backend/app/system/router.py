import numpy
import pyvista
import vtk
from fastapi import APIRouter, Depends, Request

from app import APP_VERSION
from app.config import Settings
from app.datasets.formats import FORMATS
from app.datasets.samples import SAMPLES
from app.deps import get_settings

router = APIRouter(tags=["system"])

FEATURES = {
    "dashboard": {"implemented": True, "phase": 1},
    "project_library": {"implemented": True, "phase": 1},
    "data_visualization_studio": {"implemented": True, "phase": 1},
    "scientific_simulation_lab": {"implemented": False, "phase": 2},
    "molecular_visualization_studio": {"implemented": False, "phase": None},
    "medical_biological_visualization": {"implemented": False, "phase": None},
    "animation_studio": {"implemented": False, "phase": 4},
    "publication_figure_studio": {"implemented": False, "phase": 5},
    "render_queue": {"implemented": False, "phase": 4},
    "node_editor": {"implemented": False, "phase": 3},
    "ai_assistant": {"implemented": False, "phase": 3},
    "undo_redo": {"implemented": False, "phase": 3},
}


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
        "libraries": {"vtk": vtk.vtkVersion.GetVTKVersion(), "pyvista": pyvista.__version__, "numpy": numpy.__version__},
    }


@router.get("/capabilities")
async def capabilities(settings: Settings = Depends(get_settings)):
    """실제로 되는 것만 implemented=True."""
    return {
        "formats": list(FORMATS),
        "features": FEATURES,
        "samples": [{"name": name, **info} for name, info in SAMPLES.items()],
        "limits": {
            "max_upload_mb": settings.max_upload_mb,
            "max_display_points": settings.max_display_points,
            "max_display_triangles": settings.max_display_triangles,
        },
    }
