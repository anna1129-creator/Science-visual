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
    assert scene["view"] == {"grid": True, "axes": True, "up_axis": "y", "background": "#0d1117"}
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


def test_too_many_objects():
    with pytest.raises(ValidationError):
        Scene.model_validate({"objects": [obj(f"o{i}") for i in range(2001)]})
