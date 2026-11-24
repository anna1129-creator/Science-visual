"""유선 위 입자 위치.

유선 결과의 점마다 VTK 가 적어 준 적분 시간(IntegrationTime, τ)을 쓴다.
입자는 τ 가 커지는 쪽(흐름 방향)으로 움직이고, 애니메이션 시각 t 에서 τ = t · time_scale 만큼 간다.
적분기가 남긴 점 사이는 τ 로 선형 보간한다(화면 features/editor/animation/particles.ts 와 같은 규칙).
"""

import numpy as np

from app.render.geometry import chains


def positions_at(points: np.ndarray, tau: np.ndarray, segments: np.ndarray, per_line: int, travel: float) -> np.ndarray:
    """모든 입자의 위치 (개수, 3). travel = t · time_scale (적분 시간 단위)."""
    found = []
    for chain in chains(segments):
        idx = np.asarray(chain)
        times = tau[idx].astype(np.float64)
        order = np.argsort(times, kind="stable")
        idx, times = idx[order], times[order]
        span = float(times[-1] - times[0])
        if not np.isfinite(span) or span <= 0:
            continue
        for k in range(per_line):
            phase = times[0] + ((travel + k * span / per_line) % span)
            x = np.interp(phase, times, points[idx, 0])
            y = np.interp(phase, times, points[idx, 1])
            z = np.interp(phase, times, points[idx, 2])
            found.append((x, y, z))
    return np.asarray(found, dtype=np.float64).reshape(-1, 3)
