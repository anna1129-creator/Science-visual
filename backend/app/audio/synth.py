"""배경음악 · 효과음을 코드로 합성한다(2026-12-08 사용자: 무료 음악 고르기, "우주에 웅웅거리는 웅장한" 느낌).

내려받은 음원이 없어 저작권 · 사용 허락 문제가 없고, 인터넷 · AI 없이 같은 입력이면 늘 같은 소리가 난다(seed).
- 분위기(mood): ambient(화음이 바뀌고 맑은 음이 울리는 배경음악), space_drone(낮게 웅웅거리는 우주 · 웅장), nebula(같은 느낌의 다른 곡: 천천히 열렸다 닫히는 화음), warm_pad(따뜻한 화음), tension(긴장: 가까운 음이 맥놀이), quiet(조용한 높은 음).
- 효과음: 장면이 바뀌는 시각마다 바람 소리(whoosh), 시작에 낮은 울림(boom).
결과는 48 kHz 스테레오 16비트 WAV. 영상에 넣는 것은 mux.py.
"""

from __future__ import annotations

import wave
from pathlib import Path
from typing import Literal

import numpy as np

from app.lazy import lazy
signal = lazy("scipy.signal")

Mood = Literal["ambient", "space_drone", "nebula", "warm_pad", "tension", "quiet"]
MOODS: tuple[str, ...] = ("ambient", "space_drone", "nebula", "warm_pad", "tension", "quiet")
RATE = 48_000
MUSIC_PEAK = 0.5  # 음악 최고 크기(효과음이 얹힐 자리를 남긴다)
SFX_PEAK = 0.45
FADE_IN, FADE_OUT = 3.0, 4.0


def _times(seconds: float) -> np.ndarray:
    return np.arange(int(round(seconds * RATE))) / RATE


def _voice(t: np.ndarray, freq: float, rng: np.random.Generator, harmonics: int = 1, detune: float = 0.25) -> np.ndarray:
    """한 음: 살짝 어긋난 두 소리를 겹쳐(합창 효과) 천천히 흔들리게. harmonics>1 이면 배음(1/n)을 더해 두껍게."""
    out = np.zeros_like(t)
    for n in range(1, harmonics + 1):
        for sign in (-1, 1):
            phase = rng.uniform(0, 2 * np.pi)
            wobble = 0.002 * np.sin(2 * np.pi * rng.uniform(0.03, 0.08) * t + phase)  # 아주 느린 음높이 흔들림
            out += np.sin(2 * np.pi * (freq * n + sign * detune) * t * (1 + wobble) + phase) / n
    return out


def _swell(t: np.ndarray, rate: float, depth: float, rng: np.random.Generator) -> np.ndarray:
    """천천히 커졌다 작아지는 크기(1-depth ~ 1)."""
    return 1 - depth * (0.5 + 0.5 * np.sin(2 * np.pi * rate * t + rng.uniform(0, 2 * np.pi)))


def _lowpass(x: np.ndarray, cutoff: float) -> np.ndarray:
    sos = signal.butter(2, cutoff, btype="low", fs=RATE, output="sos")
    return signal.sosfilt(sos, x)


def _bandpass(x: np.ndarray, low: float, high: float) -> np.ndarray:
    sos = signal.butter(2, [low, high], btype="band", fs=RATE, output="sos")
    return signal.sosfilt(sos, x)


def _opening(x: np.ndarray, seconds: float, low: float = 250.0, high: float = 1600.0, blocks: int = 48) -> np.ndarray:
    """걸러 내는 높이가 곡 가운데로 갈수록 올라갔다 내려옴(소리가 천천히 열렸다 닫힘). 구간마다 거른 뒤 겹쳐 이어 붙인다."""
    n = x.size
    edges = np.linspace(0, n, blocks + 1).astype(int)
    out = np.zeros_like(x)
    for k in range(blocks):
        cutoff = low + (high - low) * np.sin(np.pi * (k + 0.5) / blocks) ** 2
        a, b = edges[k], edges[k + 1]
        pad = (b - a) // 2
        lo, hi = max(0, a - pad), min(n, b + pad)
        filtered = _lowpass(x[lo:hi], cutoff)
        window = np.hanning(hi - lo)
        out[lo:hi] += filtered * window
    weight = np.zeros(n)
    for k in range(blocks):
        a, b = edges[k], edges[k + 1]
        pad = (b - a) // 2
        lo, hi = max(0, a - pad), min(n, b + pad)
        weight[lo:hi] += np.hanning(hi - lo)
    return out / np.maximum(weight, 1e-6)


def _normalize(x: np.ndarray, peak: float) -> np.ndarray:
    top = float(np.max(np.abs(x))) if x.size else 0.0
    return x * (peak / top) if top > 0 else x


def _fades(x: np.ndarray, fade_in: float, fade_out: float) -> np.ndarray:
    n = x.shape[-1]
    env = np.ones(n)
    a, b = min(n, int(fade_in * RATE)), min(n, int(fade_out * RATE))
    if a:
        env[:a] = np.linspace(0, 1, a) ** 2
    if b:
        env[n - b:] *= np.linspace(1, 0, b) ** 2
    return x * env


def music(seconds: float, mood: Mood, seed: int = 7) -> np.ndarray:
    """분위기 하나의 배경음(스테레오, shape (2, n))."""
    rng = np.random.default_rng(seed)
    t = _times(seconds)
    channels = []
    for side in range(2):  # 왼쪽 · 오른쪽을 조금 다르게 만들어 넓게 들리게
        r = np.random.default_rng(seed * 10 + side)
        if mood == "space_drone":
            base = 0.9 * _voice(t, 41.2, r, 2, 0.18) + 0.7 * _voice(t, 61.7, r, 2, 0.22) + 0.35 * _voice(t, 82.4, r, 3, 0.3)
            air = _lowpass(r.standard_normal(t.size), 260) * 2.2 * _swell(t, 0.04, 0.7, r)  # 낮은 바람 같은 잡음
            shimmer = 0.06 * _voice(t, 659.3, r, 1, 0.8) * _swell(t, 0.025, 0.9, r)
            x = base * _swell(t, 0.05, 0.35, r) + air + shimmer
        elif mood == "warm_pad":
            chord = (146.8, 185.0, 220.0, 277.2)  # D3 F#3 A3 C#4
            x = sum(_voice(t, f, r, 4, 0.35) for f in chord)
            x = _lowpass(x, 1400) * _swell(t, 0.06, 0.3, r) + 0.5 * _voice(t, 73.4, r, 2, 0.2)
        elif mood == "tension":
            x = _voice(t, 55.0, r, 3, 0.15) + 0.8 * _voice(t, 58.3, r, 3, 0.15)  # 반음 차이 → 느린 맥놀이
            x = x * _swell(t, 0.11, 0.5, r) + 0.08 * _voice(t, 1244.5, r, 1, 1.2) * _swell(t, 0.07, 0.95, r)
        elif mood == "nebula":
            # 우주 드론과 같은 낮고 큰 느낌, 다른 곡: G 아래 낮은 울림 + 화음이 곡 가운데로 갈수록 천천히 밝아졌다 어두워짐
            low = 0.9 * _voice(t, 49.0, r, 2, 0.15) + 0.6 * _voice(t, 73.4, r, 2, 0.2)
            pad = sum(_voice(t, f, r, 3, 0.3) for f in (98.0, 146.8, 220.0, 246.9))
            x = low * _swell(t, 0.035, 0.3, r) + 0.45 * _opening(pad, seconds)
            x += _bandpass(r.standard_normal(t.size), 350, 900) * 0.35 * _swell(t, 0.03, 0.8, r)  # 먼 바람 같은 잡음
        elif mood == "ambient":
            x = _ambient(t, r, side)
        else:  # quiet
            x = 0.6 * _voice(t, 523.3, r, 1, 0.5) + 0.5 * _voice(t, 784.0, r, 1, 0.6) + 0.3 * _voice(t, 261.6, r, 2, 0.3)
            x = _lowpass(x, 2500) * _swell(t, 0.04, 0.6, r)
        channels.append(x)
    del rng
    stereo = np.vstack(channels)
    return _normalize(_fades(stereo, FADE_IN, FADE_OUT), MUSIC_PEAK)


# ambient: 드론만 있는 것과 달리 화음이 바뀌고 위에 맑은 음이 하나씩 울리는 배경음악(12/8 사용자: "우웅 소리만 있고 배경음악 느낌이 안 든다").
# 화음 진행 Am → F → C → G (6초씩), 낮은 음 · 부드러운 화음 · 맑은 음(화음 안의 음을 천천히 하나씩) · 메아리.
NOTE = {"A1": 55.0, "F1": 43.65, "C2": 65.41, "G1": 49.0, "A2": 110.0, "C3": 130.81, "E3": 164.81, "F2": 87.31, "G2": 98.0, "B2": 123.47,
        "D3": 146.83, "G3": 196.0, "A4": 440.0, "C5": 523.25, "E5": 659.25, "F4": 349.23, "A4b": 440.0, "C4": 261.63, "E4": 329.63,
        "G4": 392.0, "B4": 493.88, "D5": 587.33, "G5": 783.99}
PROGRESSION = [  # (낮은 음, 화음, 맑은 음 후보)
    ("A1", ("A2", "C3", "E3"), ("A4", "C5", "E5", "E4")),
    ("F1", ("F2", "A2", "C3"), ("F4", "A4", "C5", "C4")),
    ("C2", ("C3", "E3", "G3"), ("C5", "E5", "G4", "E4")),
    ("G1", ("G2", "B2", "D3"), ("G4", "B4", "D5", "D5")),
]
CHORD_SECONDS = 6.0


def _bell(seconds: float, freq: float) -> np.ndarray:
    """맑은 음 하나: 빨리 올라와 천천히 사라짐(배음 둘)."""
    t = _times(seconds)
    env = (1 - np.exp(-t * 60)) * np.exp(-t * 1.6)
    return env * (np.sin(2 * np.pi * freq * t) + 0.3 * np.sin(2 * np.pi * 2 * freq * t) + 0.12 * np.sin(2 * np.pi * 3.01 * freq * t))


def _ambient(t: np.ndarray, r: np.random.Generator, side: int) -> np.ndarray:
    n = t.size
    out = np.zeros(n)
    step = int(CHORD_SECONDS * RATE)
    blend = int(1.5 * RATE)  # 화음이 겹쳐 바뀌는 길이
    k = 0
    for start in range(0, n, step):
        root, chord, tops = PROGRESSION[k % len(PROGRESSION)]
        a, b = max(0, start - blend), min(n, start + step + blend)
        tt = t[a:b] - t[a]
        env = np.minimum(1, np.minimum(tt / (blend / RATE), (tt[-1] - tt) / (blend / RATE) + 1e-9))
        env = np.clip(env, 0, 1) ** 1.5
        pad = sum(_voice(tt, NOTE[name], r, 3, 0.4) for name in chord) / 3
        bass = _voice(tt, NOTE[root], r, 2, 0.1)
        out[a:b] += env * (0.55 * _lowpass(pad, 1100) + 0.6 * bass)
        beat = 0.75 * (1 + side * 0.02)  # 맑은 음 간격(초), 왼 · 오른쪽을 조금 어긋나게
        for j in range(int(CHORD_SECONDS / beat)):
            if r.random() < 0.35:  # 쉬는 자리
                continue
            at = start + int(j * beat * RATE)
            if at >= n:
                break
            note = _bell(3.0, NOTE[tops[r.integers(len(tops))]]) * 0.22
            end = min(n, at + note.size)
            out[at:end] += note[: end - at]
        k += 1
    echo = np.zeros(n)  # 메아리: 늦게 · 작게 겹쳐 넓은 공간처럼
    for delay, gain in ((0.33, 0.35), (0.71, 0.2), (1.13, 0.1)):
        d = int((delay + side * 0.04) * RATE)
        echo[d:] += out[:-d] * gain
    drone = 0.25 * _voice(t, 55.0, r, 1, 0.1) * _swell(t, 0.04, 0.5, r)
    return out + echo + drone


def whoosh(seconds: float = 1.4, seed: int = 3) -> np.ndarray:
    """바람 소리: 걸러 낸 잡음이 높아졌다 낮아지며 지나감(가운데가 가장 큼)."""
    rng = np.random.default_rng(seed)
    t = _times(seconds)
    noise = rng.standard_normal(t.size)
    out = np.zeros_like(t)
    steps = 24  # 걸러 내는 높이를 조금씩 옮겨 가며 이어 붙임(쓸고 지나가는 소리)
    edges = np.linspace(0, t.size, steps + 1).astype(int)
    for k in range(steps):
        a, b = edges[k], edges[k + 1]
        centre = 300 + 2200 * np.sin(np.pi * (k + 0.5) / steps)
        out[a:b] = _bandpass(noise, centre * 0.6, min(centre * 1.6, RATE / 2 - 100))[a:b]
    env = np.sin(np.pi * np.clip(t / seconds, 0, 1)) ** 3
    return out * env


def boom(seconds: float = 3.5) -> np.ndarray:
    """낮은 울림: 낮아지며 사라지는 낮은 음 + 짧은 타격 잡음."""
    t = _times(seconds)
    freq = 38 + 30 * np.exp(-t * 4)
    phase = 2 * np.pi * np.cumsum(freq) / RATE
    body = np.sin(phase) * np.exp(-t * 1.3)
    hit = _lowpass(np.random.default_rng(5).standard_normal(t.size), 180) * np.exp(-t * 18) * 3
    return body + hit


def soundtrack(seconds: float, mood: Mood | None, cuts: list[float] = (), sfx: bool = False, seed: int = 7) -> np.ndarray:
    """영상 길이만큼: 배경음(없으면 무음) + 장면 바뀌는 곳마다 바람 소리 · 시작 울림. shape (2, n), -1~1."""
    n = int(round(seconds * RATE))
    out = music(seconds, mood, seed) if mood else np.zeros((2, n))
    if sfx:
        layer = np.zeros(n)
        hit = boom()
        start = int(0.2 * RATE)
        end = min(n, start + hit.size)
        layer[start:end] += hit[: end - start]
        for i, cut in enumerate(cuts):
            w = whoosh(seed=seed + i)
            a = int((cut - 0.7) * RATE)  # 바람 소리 가운데가 장면 바뀌는 순간에 오게
            lo, hi = max(0, a), min(n, a + w.size)
            if hi > lo:
                layer[lo:hi] += w[lo - a: hi - a]
        layer = _normalize(layer, SFX_PEAK)
        out = out + np.vstack([layer, layer])
    return np.clip(out, -1, 1)


def write_wav(path: Path, audio: np.ndarray) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(audio, -1, 1).T * 32767).astype("<i2")
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(RATE)
        wav.writeframes(pcm.tobytes())
    return path
