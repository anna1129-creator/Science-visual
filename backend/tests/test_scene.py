import pytest
from pydantic import ValidationError

from app.projects.scene import Scene, empty_scene, remap_datasets


def obj(object_id: str, kind: str = "group", parent: str | None = None, **extra) -> dict:
    """장면 물체 하나."""
    base = {"id": object_id, "name": object_id, "type": kind, "parent_id": parent}
    if kind == "geometry":
        base["shape"] = {"kind": "box"}
    if kind == "dataset":
        base["data"] = {"dataset_id": 1}
    if kind == "light":
        base["light"] = {"kind": "directional"}
    return {**base, **extra}


def test_empty_scene_defaults():
    scene = empty_scene()
    assert scene["version"] == 1
    assert scene["objects"] == []
    assert scene["view"] == {"grid": True, "axes": True, "up_axis": "y", "background": "#0d1117", "look": None}
    assert scene["section"]["enabled"] is False


@pytest.mark.parametrize("kind", ["group", "geometry", "dataset", "light"])
def test_each_type_valid(kind):
    Scene.model_validate({"objects": [obj("a", kind)]})


@pytest.mark.parametrize(
    "kind, extra",
    [
        ("group", {"shape": {"kind": "box"}}),
        ("geometry", {"shape": None}),
        ("dataset", {"data": None}),
        ("light", {"data": {"dataset_id": 1}}),
    ],
)
def test_parts_must_match_type(kind, extra):
    with pytest.raises(ValidationError):
        Scene.model_validate({"objects": [obj("a", kind, **extra)]})


def test_duplicate_ids_rejected():
    with pytest.raises(ValidationError, match="duplicate"):
        Scene.model_validate({"objects": [obj("a"), obj("a")]})


def test_missing_parent_rejected():
    with pytest.raises(ValidationError, match="not found"):
        Scene.model_validate({"objects": [obj("a", parent="ghost")]})


def test_parent_must_be_group():
    with pytest.raises(ValidationError, match="not a group"):
        Scene.model_validate({"objects": [obj("box", "geometry"), obj("b", "geometry", parent="box")]})


def test_nested_groups_ok():
    scene = Scene.model_validate({"objects": [obj("g1"), obj("g2", parent="g1"), obj("b", "geometry", parent="g2")]})
    assert len(scene.objects) == 3


def test_cycle_rejected():
    with pytest.raises(ValidationError, match="cycle"):
        Scene.model_validate({"objects": [obj("a", parent="b"), obj("b", parent="a")]})


def test_self_parent_rejected():
    with pytest.raises(ValidationError, match="cycle"):
        Scene.model_validate({"objects": [obj("a", parent="a")]})


@pytest.mark.parametrize("bad", [[0, 0], [0, 0, 0, 0], ["x", 0, 0]])
def test_vector_shape(bad):
    with pytest.raises(ValidationError):
        Scene.model_validate({"objects": [obj("a", transform={"position": bad})]})


def test_nonfinite_rejected():
    with pytest.raises(ValidationError):
        Scene.model_validate({"objects": [obj("a", transform={"position": [float("nan"), 0, 0]})]})


def test_zero_scale_rejected():
    with pytest.raises(ValidationError, match="scale"):
        Scene.model_validate({"objects": [obj("a", transform={"scale": [1, 0, 1]})]})


def test_negative_scale_allowed_for_mirroring():
    Scene.model_validate({"objects": [obj("a", transform={"scale": [-1, 1, 1]})]})


def test_shape_size_positive():
    with pytest.raises(ValidationError):
        Scene.model_validate({"objects": [obj("a", "geometry", shape={"kind": "box", "size": [1, -1, 1]})]})


@pytest.mark.parametrize("opacity", [-0.1, 1.1])
def test_opacity_range(opacity):
    with pytest.raises(ValidationError):
        Scene.model_validate({"objects": [obj("a", opacity=opacity)]})


def test_custom_range_needs_min_below_max():
    with pytest.raises(ValidationError, match="min < max"):
        Scene.model_validate(
            {"objects": [obj("a", "dataset", data={"dataset_id": 1, "range": {"mode": "custom", "min": 5, "max": 5}})]}
        )


def test_custom_range_ok():
    scene = Scene.model_validate(
        {"objects": [obj("a", "dataset", data={"dataset_id": 1, "range": {"mode": "custom", "min": 0, "max": 1}})]}
    )
    assert scene.objects[0].data.range.max == 1


@pytest.mark.parametrize("component", [None, 0, 2, "magnitude"])
def test_component_values(component):
    Scene.model_validate({"objects": [obj("a", "dataset", data={"dataset_id": 1, "component": component})]})


@pytest.mark.parametrize("component", [-1, 9, "x"])
def test_component_invalid(component):
    with pytest.raises(ValidationError):
        Scene.model_validate({"objects": [obj("a", "dataset", data={"dataset_id": 1, "component": component})]})


def test_unknown_color_map_rejected():
    with pytest.raises(ValidationError):
        Scene.model_validate({"objects": [obj("a", "dataset", data={"dataset_id": 1, "color_map": "rainbow"})]})


def test_unknown_field_rejected():
    with pytest.raises(ValidationError):
        Scene.model_validate({"objects": [obj("a", secret=1)]})


@pytest.mark.parametrize("object_id", ["", "a b", "a/b", "x" * 65])
def test_bad_ids(object_id):
    with pytest.raises(ValidationError):
        Scene.model_validate({"objects": [obj(object_id)]})


def test_bad_color():
    with pytest.raises(ValidationError):
        Scene.model_validate({"objects": [obj("a", material={"base_color": "red"})]})


def test_up_axis_choice():
    assert Scene.model_validate({"view": {"up_axis": "z"}}).view.up_axis == "z"
    with pytest.raises(ValidationError):
        Scene.model_validate({"view": {"up_axis": "w"}})


def test_camera_fov_range():
    with pytest.raises(ValidationError):
        Scene.model_validate({"camera": {"position": [0, 0, 5], "target": [0, 0, 0], "fov": 200}})


def test_dataset_ids():
    scene = Scene.model_validate(
        {"objects": [obj("a", "dataset"), obj("b", "dataset", data={"dataset_id": 7}), obj("c", "geometry")]}
    )
    assert scene.dataset_ids() == {1, 7}


def test_remap_datasets():
    scene = Scene.model_validate({"objects": [obj("a", "dataset"), obj("g")]}).model_dump()
    mapped = remap_datasets(scene, {1: 42})
    assert mapped["objects"][0]["data"]["dataset_id"] == 42
    assert scene["objects"][0]["data"]["dataset_id"] == 1


def test_remap_requires_every_dataset():
    scene = Scene.model_validate({"objects": [obj("a", "dataset")]}).model_dump()
    with pytest.raises(ValueError):
        remap_datasets(scene, {})


def analysis_obj(object_id: str = "a", **params) -> dict:
    """계산 물체."""
    return {
        "id": object_id,
        "name": object_id,
        "type": "analysis",
        "analysis": {"dataset_id": 1, "params": params or {"kind": "slice", "origin": [0, 0, 0], "normal": [0, 0, 1]}},
        "data": {"dataset_id": 1},
    }


def test_analysis_object_valid():
    scene = Scene.model_validate({"objects": [analysis_obj()]})
    assert scene.objects[0].analysis.params.kind == "slice"
    assert scene.dataset_ids() == {1}


def test_analysis_needs_both_parts():
    obj = analysis_obj()
    del obj["data"]
    with pytest.raises(ValidationError):
        Scene.model_validate({"objects": [obj]})


def test_analysis_params_validated_in_scene():
    with pytest.raises(ValidationError):
        Scene.model_validate({"objects": [analysis_obj(kind="threshold", variable="point:f", lower=3, upper=1)]})


def test_analysis_cannot_use_series():
    obj = analysis_obj()
    obj["data"]["series_id"] = 2
    with pytest.raises(ValidationError, match="time series"):
        Scene.model_validate({"objects": [obj]})


def test_dataset_part_not_allowed_analysis():
    dataset_obj = {"id": "d", "name": "d", "type": "dataset", "data": {"dataset_id": 1}, "analysis": analysis_obj()["analysis"]}
    with pytest.raises(ValidationError):
        Scene.model_validate({"objects": [dataset_obj]})


@pytest.mark.parametrize("field, value", [("time_index", -1), ("series_id", 0), ("line_width", 0), ("glyph_scale", 0)])
def test_binding_limits(field, value):
    with pytest.raises(ValidationError):
        Scene.model_validate({"objects": [obj("a", "dataset", data={"dataset_id": 1, field: value})]})


def test_series_bindings():
    scene = Scene.model_validate(
        {"objects": [obj("a", "dataset", data={"dataset_id": 1, "series_id": 4, "time_index": 2}), obj("b", "dataset")]}
    )
    assert [b.series_id for b in scene.series_bindings()] == [4]


def test_remap_series_and_analysis():
    scene = Scene.model_validate(
        {"objects": [obj("a", "dataset", data={"dataset_id": 1, "series_id": 4}), analysis_obj("b")]}
    ).model_dump()
    mapped = remap_datasets(scene, {1: 10}, {4: 40})
    assert mapped["objects"][0]["data"] == {**mapped["objects"][0]["data"], "dataset_id": 10, "series_id": 40}
    assert mapped["objects"][1]["analysis"]["dataset_id"] == 10


def test_remap_requires_series():
    scene = Scene.model_validate({"objects": [obj("a", "dataset", data={"dataset_id": 1, "series_id": 4})]}).model_dump()
    with pytest.raises(ValueError):
        remap_datasets(scene, {1: 10})


def test_too_many_objects():
    with pytest.raises(ValidationError):
        Scene.model_validate({"objects": [obj(f"o{i}") for i in range(2001)]})


def test_helix_gets_default_settings():
    scene = Scene.model_validate({"objects": [obj("h", "geometry", shape={"kind": "helix"})]})
    helix = scene.objects[0].shape.helix
    assert helix.handedness == "right"
    assert (helix.turns, helix.radius, helix.pitch, helix.tube_radius) == (3.0, 0.5, 0.4, 0.05)


def test_helix_left_handed_round_trip():
    shape = {"kind": "helix", "helix": {"handedness": "left", "turns": 2.5, "radius": 1, "pitch": 0.3, "tube_radius": 0.02}}
    scene = Scene.model_validate({"objects": [obj("h", "geometry", shape=shape)]})
    assert scene.model_dump()["objects"][0]["shape"]["helix"]["handedness"] == "left"


@pytest.mark.parametrize(
    "helix",
    [
        {"handedness": "up"},
        {"turns": 0},
        {"turns": 51},
        {"radius": -1},
        {"pitch": 0},
        {"tube_radius": 0},
        {"extra": 1},
    ],
)
def test_helix_settings_checked(helix):
    with pytest.raises(ValidationError):
        Scene.model_validate({"objects": [obj("h", "geometry", shape={"kind": "helix", "helix": helix})]})


def test_helix_settings_kept_when_kind_changes():
    shape = {"kind": "box", "helix": {"handedness": "left"}}
    scene = Scene.model_validate({"objects": [obj("h", "geometry", shape=shape)]})
    assert scene.objects[0].shape.helix.handedness == "left"


def _animated(animation: dict, objects: list | None = None) -> dict:
    """애니메이션이 있는 장면."""
    return {"objects": objects if objects is not None else [obj("b", "geometry")], "animation": animation}


def test_animation_defaults():
    anim = Scene.model_validate({}).animation
    assert (anim.duration, anim.fps, anim.interpolation) == (10.0, 30, "smooth")
    assert anim.data_time.enabled is False and anim.camera == [] and anim.tracks == []


def test_animation_keys_valid():
    key = {"time": 1, "position": [0, 0, 0], "rotation": [0, 0, 0], "scale": [1, 1, 1], "opacity": 0.5}
    scene = Scene.model_validate(_animated({
        "duration": 5,
        "camera": [{"time": 0, "position": [0, 0, 5], "target": [0, 0, 0]}],
        "tracks": [{"object_id": "b", "transform": [key]}],
        "data_time": {"enabled": True, "steps_per_second": 2},
    }))
    assert scene.animation.tracks[0].transform[0].opacity == 0.5


@pytest.mark.parametrize(
    "animation",
    [
        {"duration": 0},
        {"fps": 0},
        {"fps": 121},
        {"duration": 2, "camera": [{"time": 3, "position": [0, 0, 1], "target": [0, 0, 0]}]},
        {"camera": [{"time": 1, "position": [0, 0, 1], "target": [0, 0, 0]}, {"time": 1, "position": [0, 0, 2], "target": [0, 0, 0]}]},
        {"tracks": [{"object_id": "nope"}]},
        {"tracks": [{"object_id": "b"}, {"object_id": "b"}]},
        {"tracks": [{"object_id": "b", "transform": [{"time": 0, "position": [0, 0, 0], "rotation": [0, 0, 0], "scale": [0, 1, 1]}]}]},
        {"tracks": [{"object_id": "b", "color_range": [{"time": 0, "min": 0, "max": 1}]}]},
        {"tracks": [{"object_id": "b", "color_range": [{"time": 0, "min": 1, "max": 1}]}]},
        {"data_time": {"steps_per_second": 0}},
        {"particles": [{"object_id": "b"}]},
        {"interpolation": "cubic"},
    ],
)
def test_animation_rejects(animation):
    with pytest.raises(ValidationError):
        Scene.model_validate(_animated(animation))
