import math

import numpy as np
import pytest

from app.render import geometry, particles, timeline


# --- 타임라인(화면 evaluate.test.ts 와 같은 값) ---


def test_frame_times():
    times = timeline.frame_times(1.0, 4)
    assert times == [0.0, 0.25, 0.5, 0.75]
    assert timeline.frame_times(0.01, 30) == [0.0]


def test_ease():
    assert timeline.ease(0.5, "linear") == 0.5
    assert timeline.ease(0.5, "smooth") == 0.5
    assert timeline.ease(0.25, "smooth") == pytest.approx(0.15625)
    assert timeline.ease(2, "linear") == 1


CAM = [
    {"time": 0, "position": [0, 0, 10], "target": [0, 0, 0], "fov": 50},
    {"time": 2, "position": [10, 0, 0], "target": [0, 2, 0], "fov": 30},
]


def test_camera_between_keys():
    c = timeline.camera_at({"camera": CAM, "interpolation": "linear"}, 1.0, None)
    assert c["position"] == pytest.approx([5, 0, 5])
    assert c["target"] == pytest.approx([0, 1, 0])
    assert c["fov"] == pytest.approx(40)
    smooth = timeline.camera_at({"camera": CAM, "interpolation": "smooth"}, 0.5, None)
    assert smooth["position"][0] == pytest.approx(10 * 0.15625)


def test_camera_outside_keys_holds_and_falls_back():
    anim = {"camera": CAM, "interpolation": "linear"}
    assert timeline.camera_at(anim, -1, None)["position"] == [0, 0, 10]
    assert timeline.camera_at(anim, 5, None)["fov"] == 30
    assert timeline.camera_at({"camera": []}, 1, {"position": [1, 1, 1]}) == {"position": [1, 1, 1]}


def test_object_visible_holds_previous_key():
    obj = {"transform": {"position": [0, 0, 0], "rotation": [0, 0, 0], "scale": [1, 1, 1]}, "opacity": 1, "visible": True}
    track = {
        "transform": [
            {"time": 0, "position": [0, 0, 0], "rotation": [0, 0, 0], "scale": [1, 1, 1], "opacity": 1, "visible": True},
            {"time": 1, "position": [2, 0, 0], "rotation": [0, 90, 0], "scale": [3, 1, 1], "opacity": 0, "visible": False},
        ]
    }
    mid = timeline.object_at(track, obj, 0.5, "linear")
    assert mid["position"] == [1, 0, 0] and mid["rotation"] == [0, 45, 0] and mid["scale"] == [2, 1, 1]
    assert mid["opacity"] == 0.5 and mid["visible"] is True
    assert timeline.object_at(track, obj, 1.0, "linear")["visible"] is False
    assert timeline.object_at(None, obj, 3, "linear")["position"] == [0, 0, 0]


def test_range_keys():
    track = {"color_range": [{"time": 0, "min": 0, "max": 10}, {"time": 4, "min": 2, "max": 6}]}
    assert timeline.range_at(track, 2, "linear") == pytest.approx((1, 8))
    assert timeline.range_at({"color_range": []}, 2, "linear") is None


@pytest.mark.parametrize(
    ("t", "data_time", "count", "own", "expected"),
    [
        (0.0, {"enabled": False}, 5, 3, 3),
        (0.0, {"enabled": True, "steps_per_second": 2, "start_step": 0}, 5, 3, 0),
        (0.49, {"enabled": True, "steps_per_second": 2, "start_step": 0}, 5, 0, 0),
        (0.5, {"enabled": True, "steps_per_second": 2, "start_step": 0}, 5, 0, 1),
        (0.1 * 3, {"enabled": True, "steps_per_second": 10, "start_step": 0}, 5, 0, 3),
        (9.0, {"enabled": True, "steps_per_second": 1, "start_step": 1}, 5, 0, 4),
        (9.0, {"enabled": True, "steps_per_second": 1, "start_step": 1, "loop": True}, 5, 0, 2),
        (1.0, {"enabled": True, "steps_per_second": 1, "start_step": 9}, 5, 0, 4),
        (5.0, {"enabled": True, "steps_per_second": 1}, 1, 0, 0),
    ],
)
def test_data_step_holds_real_steps(t, data_time, count, own, expected):
    assert timeline.data_step(data_time, t, count, own) == expected


# --- 입자 ---


def test_particles_follow_integration_time():
    points = np.array([[0, 0, 0], [1, 0, 0], [3, 0, 0]], dtype=float)
    tau = np.array([0.0, 1.0, 2.0])
    segments = np.array([[0, 1], [1, 2]])
    p = particles.positions_at(points, tau, segments, per_line=1, travel=1.5)
    assert p.tolist() == [[2.0, 0.0, 0.0]]
    two = particles.positions_at(points, tau, segments, per_line=2, travel=0.0)
    assert two[:, 0].tolist() == [0.0, 1.0]
    wrapped = particles.positions_at(points, tau, segments, per_line=1, travel=2.5)
    assert wrapped[0, 0] == pytest.approx(0.5)


def test_particles_backward_branch_moves_downstream():
    """뒤로 적분한 가지는 τ 가 음수 → 씨앗 쪽으로(흐름 방향) 움직인다."""
    points = np.array([[0, 0, 0], [-1, 0, 0], [-2, 0, 0]], dtype=float)
    tau = np.array([0.0, -1.0, -2.0])
    p = particles.positions_at(points, tau, np.array([[0, 1], [1, 2]]), per_line=1, travel=0.5)
    assert p[0, 0] == pytest.approx(-1.5)


def test_particles_skip_degenerate_lines():
    points = np.zeros((2, 3))
    assert particles.positions_at(points, np.zeros(2), np.array([[0, 1]]), 3, 0).shape == (0, 3)


# --- 도형 ---


def test_icosphere_is_on_unit_sphere():
    v, f = geometry.icosphere(1)
    assert len(v) == 42 and len(f) == 80
    assert np.allclose(np.linalg.norm(v, axis=1), 1)


def test_spheres_owner_and_radius():
    v, f, owner = geometry.spheres(np.array([[0, 0, 0], [5, 0, 0]]), 0.5)
    assert len(v) == 84 and f.max() == 83
    assert np.allclose(np.linalg.norm(v[owner == 1] - [5, 0, 0], axis=1), 0.5)


def test_tube_follows_path_at_constant_radius():
    path = np.array([[0, 0, 0], [1, 0, 0], [2, 1, 0], [3, 1, 1]], dtype=float)
    v, f, owner = geometry.tube(path, 0.1, sides=6)
    assert len(v) == 4 * 6 and len(f) == 3 * 6 * 2
    for i in range(4):
        assert np.allclose(np.linalg.norm(v[owner == i] - path[i], axis=1), 0.1)


def test_lines_keep_point_owners():
    positions = np.array([[0, 0, 0], [1, 0, 0], [2, 0, 0], [5, 5, 5], [6, 5, 5]], dtype=float)
    v, f, owner = geometry.lines(positions, np.array([[0, 1], [1, 2], [3, 4]]), 0.05)
    assert set(owner.tolist()) == {0, 1, 2, 3, 4}


def test_arrows_match_viewport_lengths():
    v, f, owner = geometry.arrows(np.array([[0, 0, 0], [1, 1, 1], [2, 2, 2]]), np.array([[0, 2, 0], [1, 0, 0], [0, 0, 0]]), 2.0, 3.0)
    assert set(owner.tolist()) == {0, 1}
    tip0 = v[owner == 0][10]
    assert tip0 == pytest.approx([0, 3, 0])
    tip1 = v[owner == 1][10]
    assert tip1 == pytest.approx([1 + 1.5, 1, 1])


def test_helix_tube_matches_viewport_formula():
    h = {"handedness": "right", "turns": 2, "radius": 0.5, "pitch": 0.4, "tube_radius": 0.05}
    centre = geometry.helix_points(h)
    assert centre[0] == pytest.approx([0.5, -0.4, 0])
    quarter = geometry.helix_points(h, per_turn=4)[1]
    assert quarter == pytest.approx([0, -0.3, -0.5])
    left = geometry.helix_points({**h, "handedness": "left"}, per_turn=4)[1]
    assert left[2] == pytest.approx(0.5)
    v, f, _ = geometry.helix(h)
    assert len(f) > 0 and math.isfinite(float(v.sum()))
