"""직접 그린 선 → 관: 장면 형식 확인, 부드러운 곡선이 점을 지나는지, 메시."""

import numpy as np
import pytest

from app.projects.scene import Scene
from app.render import geometry


def test_tube_shape_needs_points_and_builds_mesh():
    obj = {"id": "t1", "name": "line", "type": "geometry", "shape": {"kind": "tube", "tube": {"points": [[0, 0, 0], [1, 0, 0], [1, 1, 0]], "radius": 0.1}}}
    scene = Scene.model_validate({"objects": [obj]})
    assert scene.objects[0].shape.tube.smooth is True
    with pytest.raises(ValueError):
        Scene.model_validate({"objects": [{**obj, "shape": {"kind": "tube"}}]})
    v, f, _ = geometry.drawn_tube(scene.objects[0].shape.tube.model_dump())
    assert len(v) > 0 and len(f) > 0


def test_catmull_rom_passes_through_points():
    pts = np.array([[0, 0, 0], [1, 2, 0], [3, 1, 0], [4, 4, 1]], dtype=float)
    curve = geometry.catmull_rom(pts, per=8)
    for p in pts:
        assert np.min(np.linalg.norm(curve - p, axis=1)) < 1e-9
