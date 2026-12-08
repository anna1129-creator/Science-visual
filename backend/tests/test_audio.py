import subprocess

import numpy as np
import pytest

from app.audio import mux, synth
from app.render.pipeline import _ffmpeg


@pytest.mark.parametrize("mood", synth.MOODS)
def test_music_is_stereo_quiet_at_edges_and_repeatable(mood):
    a = synth.music(8.0, mood, seed=3)
    assert a.shape == (2, 8 * synth.RATE)
    assert np.max(np.abs(a)) == pytest.approx(synth.MUSIC_PEAK, rel=1e-6)
    assert np.max(np.abs(a[:, :100])) < 0.01 and np.max(np.abs(a[:, -100:])) < 0.01  # 서서히 들어오고 나감
    assert np.array_equal(a, synth.music(8.0, mood, seed=3))  # 같은 입력 → 같은 소리
    assert not np.array_equal(a[0], a[1])  # 왼쪽 · 오른쪽이 조금 다름(넓게)


def test_effects_land_on_scene_changes():
    a = synth.soundtrack(10.0, None, cuts=[6.0], sfx=True)
    energy = lambda t0, t1: float(np.mean(a[0, int(t0 * synth.RATE):int(t1 * synth.RATE)] ** 2))  # noqa: E731
    assert energy(5.8, 6.2) > 20 * energy(3.0, 4.0)  # 바람 소리 가운데가 장면 바뀌는 곳
    assert energy(0.2, 0.8) > 20 * energy(3.0, 4.0)  # 시작 울림
    assert np.max(np.abs(synth.soundtrack(4.0, None))) == 0  # 음악 · 효과음 없으면 무음


def test_add_soundtrack_keeps_video_and_adds_aac(tmp_path):
    ffmpeg = _ffmpeg()
    video = tmp_path / "v.mp4"
    subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=gray:s=64x36:d=3:r=12", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", str(video)], check=True)
    out = tmp_path / "with_sound.mp4"
    info = mux.add_soundtrack(ffmpeg, video, out, 3.0, "space_drone", [1.5], True)
    assert info["music"] == "space_drone" and "no AI" in info["source"]
    probe = subprocess.run([ffmpeg, "-hide_banner", "-i", str(out)], capture_output=True, text=True).stderr
    assert "Audio: aac" in probe and "Video: h264" in probe
    assert not out.with_suffix(".wav").exists()


@pytest.mark.parametrize("shape", ["sphere", "cube", "octahedron", "rhombic_dodecahedron", "cuboctahedron", "rod"])
def test_nanocrystal_width_matches_size(shape):
    from app.chiral import builders
    from app.chiral import schemas as s

    built = builders.build(s.Nanocrystal(shape=shape, size=40, corner_radius=2, resolution=48))
    verts = built.parts[0][1]
    width = verts.max(axis=0) - verts.min(axis=0)
    assert width[0] == pytest.approx(40, abs=1.5)
    assert width[1] == pytest.approx(120 if shape == "rod" else 40, abs=1.5)
