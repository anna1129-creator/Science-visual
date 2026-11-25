"""금속의 측정 복소 굴절률 n + ik (refractiveindex.info 자료, CC0).

- Au · Ag: Johnson & Christy, Phys. Rev. B 6, 4370 (1972)
- Pd · Pt: Rakić et al., Appl. Opt. 37, 5271 (1998), Brendel-Bormann 모형 표
  (Werner 2009 는 전자 에너지 손실 분광에서 얻은 값이라 가시광 반사율이 실제보다 높게 나와 쓰지 않음)

렌더(Blender 물리 도체)에는 빨강 · 초록 · 파랑 대표 파장에서의 n, k 를 넣는다. 화면 색은 수직 입사 반사율
R = ((n−1)² + k²) / ((n+1)² + k²) 를 sRGB 로 바꾼 값이다(보기용).
"""

from functools import lru_cache
from pathlib import Path

import numpy as np

DATA = Path(__file__).with_name("optics_data")
FILES = {"Au": "Au_Johnson1972.yml", "Ag": "Ag_Johnson1972.yml", "Pd": "Pd_Rakic1998.yml", "Pt": "Pt_Rakic1998.yml"}
SOURCES = {
    "Au": "Johnson & Christy, Phys. Rev. B 6, 4370 (1972)",
    "Ag": "Johnson & Christy, Phys. Rev. B 6, 4370 (1972)",
    "Pd": "Rakić et al., Appl. Opt. 37, 5271 (1998), Brendel-Bormann model",
    "Pt": "Rakić et al., Appl. Opt. 37, 5271 (1998), Brendel-Bormann model",
}
RGB_NM = (650.0, 550.0, 450.0)


@lru_cache(maxsize=None)
def table(metal: str) -> np.ndarray:
    """(파장 nm, n, k) 표. 자료 파일의 'tabulated nk' 부분만 읽는다."""
    rows = []
    reading = False
    for line in (DATA / FILES[metal]).read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("data: |"):
            reading = True
            continue
        if reading:
            parts = line.split()
            if len(parts) != 3:
                if rows:
                    break
                continue
            try:
                rows.append([float(parts[0]) * 1000.0, float(parts[1]), float(parts[2])])
            except ValueError:
                break
    out = np.asarray(rows, np.float64)
    return out[np.argsort(out[:, 0])]


def nk(metal: str, wavelength_nm: float) -> tuple[float, float]:
    """파장에서의 n, k(표 사이는 선형 보간, 표 밖이면 ValueError)."""
    t = table(metal)
    if not t[0, 0] <= wavelength_nm <= t[-1, 0]:
        raise ValueError(f"{wavelength_nm} nm outside {metal} data {t[0, 0]:.0f}–{t[-1, 0]:.0f} nm")
    return float(np.interp(wavelength_nm, t[:, 0], t[:, 1])), float(np.interp(wavelength_nm, t[:, 0], t[:, 2]))


def reflectance(n: float, k: float) -> float:
    """수직 입사 반사율."""
    return ((n - 1) ** 2 + k ** 2) / ((n + 1) ** 2 + k ** 2)


def conductor(metal: str) -> dict:
    """렌더용: 빨강 · 초록 · 파랑 파장의 n, k 와 반사율, 화면용 sRGB 색, 출처."""
    values = [nk(metal, w) for w in RGB_NM]
    refl = [reflectance(n, k) for n, k in values]
    srgb = [_linear_to_srgb(r) for r in refl]
    return {
        "metal": metal,
        "wavelengths_nm": list(RGB_NM),
        "n": [round(v[0], 4) for v in values],
        "k": [round(v[1], 4) for v in values],
        "reflectance": [round(r, 4) for r in refl],
        "srgb": "#" + "".join(f"{round(c * 255):02x}" for c in srgb),
        "source": SOURCES[metal],
    }


def _linear_to_srgb(c: float) -> float:
    c = min(max(c, 0.0), 1.0)
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055
