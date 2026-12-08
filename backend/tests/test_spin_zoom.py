"""말로 편집에 쓰는 장면 칸: 물체 트랙의 일정 속도 회전(spin) · 장면의 줌(zoom)."""

import pytest
from pydantic import ValidationError

from app.projects.scene import ObjectTrack, ShotPlan
from app.render import timeline

OBJ = {"transform": {"position": [0, 0, 0], "rotation": [15.0, 30.0, 0.0], "scale": [1, 1, 1]}, "opacity": 1.0, "visible": True}


def key(time, opacity=1.0):
    return {"time": time, "position": [0, 0, 0], "rotation": [15.0, 30.0, 0.0], "scale": [1, 1, 1], "opacity": opacity, "visible": True}


def test_spin_adds_constant_speed_on_top_of_keys():
    track = {"object_id": "a", "transform": [key(0.0, 0.0), key(2.0, 1.0)], "spin": {"axis": 1, "deg_per_s": 45.0, "start": 1.0, "end": 5.0}}
    assert timeline.object_at(track, OBJ, 0.5, "smooth")["rotation"] == [15.0, 30.0, 0.0]
    assert timeline.object_at(track, OBJ, 3.0, "smooth")["rotation"][1] == pytest.approx(30.0 + 90.0)
    assert timeline.object_at(track, OBJ, 9.0, "smooth")["rotation"][1] == pytest.approx(30.0 + 180.0)
    # 키의 불투명도는 그대로 (회전만 더함)
    assert timeline.object_at(track, OBJ, 2.0, "smooth")["opacity"] == 1.0


def test_spin_without_keys_and_without_end():
    track = {"object_id": "a", "transform": [], "spin": {"axis": 0, "deg_per_s": -10.0, "start": 0.0, "end": None}}
    state = timeline.object_at(track, OBJ, 4.0, "linear")
    assert state["rotation"][0] == pytest.approx(15.0 - 40.0)
    assert OBJ["transform"]["rotation"] == [15.0, 30.0, 0.0]  # 원본은 바뀌지 않음


def test_schema_accepts_spin_and_zoom():
    ObjectTrack.model_validate({"object_id": "a", "spin": {"axis": 2, "deg_per_s": 90, "start": 0, "end": 3}})
    assert ShotPlan.model_validate({"id": "s1"}).zoom == 1.0
    assert ShotPlan.model_validate({"id": "s1", "zoom": 2.0}).zoom == 2.0
    with pytest.raises(ValidationError):
        ObjectTrack.model_validate({"object_id": "a", "spin": {"start": 3, "end": 2}})
    with pytest.raises(ValidationError):
        ShotPlan.model_validate({"id": "s1", "zoom": 10})
