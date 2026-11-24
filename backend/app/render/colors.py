"""렌더 색: 색 지도 기준 색 · NaN 색 · 원소 색.

화면(frontend/src/lib/colormaps.ts, features/editor/molecules/molecule.ts)과 같은 표다.
tests/test_render_core.py 가 두 파일을 읽어 값이 같은지 확인한다.
"""

COLOR_MAP_STOPS = {
    "viridis": ["#440154", "#482475", "#414487", "#355f8d", "#2a788e", "#21918c", "#22a884", "#44bf70", "#7ad151", "#bddf26", "#fde725"],
    "plasma": ["#0d0887", "#41049d", "#6a00a8", "#8f0da4", "#b12a90", "#cc4778", "#e16462", "#f2844b", "#fca636", "#fcce25", "#f0f921"],
    "inferno": ["#000004", "#160b39", "#420a68", "#6a176e", "#932667", "#bc3754", "#dd513a", "#f37819", "#fca50a", "#f6d746", "#fcffa4"],
    "cividis": ["#00224e", "#123570", "#3b496c", "#575d6d", "#707173", "#8a8779", "#a69d75", "#c4b56c", "#e4cf5b", "#fee838"],
    "coolwarm": ["#3b4cc0", "#5977e3", "#7b9ff9", "#9ebeff", "#c0d4f5", "#dddcdc", "#f2cbb7", "#f7ac8e", "#ee8468", "#d65244", "#b40426"],
    "grayscale": ["#000000", "#ffffff"],
}
NAN_COLOR = (0.5, 0.5, 0.5)
ELEMENT_COLORS = {
    1: "#FFFFFF", 2: "#D9FFFF", 3: "#CC80FF", 4: "#C2FF00", 5: "#FFB5B5", 6: "#909090", 7: "#3050F8", 8: "#FF0D0D",
    9: "#90E050", 10: "#B3E3F5", 11: "#AB5CF2", 12: "#8AFF00", 13: "#BFA6A6", 14: "#F0C8A0", 15: "#FF8000", 16: "#FFFF30",
    17: "#1FF01F", 18: "#80D1E3", 19: "#8F40D4", 20: "#3DFF00", 25: "#9C7AC7", 26: "#E06633", 27: "#F090A0", 28: "#50D050",
    29: "#C88033", 30: "#7D80B0", 34: "#FFA100", 35: "#A62929", 53: "#940094",
}
UNKNOWN_ELEMENT = "#FF1493"
BOND_COLOR = "#8a8f98"
LUT_SIZE = 1024


def hex_to_rgb(value: str) -> tuple[float, float, float]:
    """'#rrggbb' → 0~1."""
    n = int(value[1:], 16)
    return ((n >> 16) & 255) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255


def sample(name: str, t: float) -> tuple[float, float, float]:
    """0~1 위치의 색(화면 sample 과 같은 선형 보간, sRGB 값끼리)."""
    stops = [hex_to_rgb(h) for h in COLOR_MAP_STOPS[name]]
    x = min(1.0, max(0.0, t)) * (len(stops) - 1)
    i = min(len(stops) - 2, int(x))
    f = x - i
    a, b = stops[i], stops[i + 1]
    return tuple(a[k] + (b[k] - a[k]) * f for k in range(3))


def lut(name: str, size: int = LUT_SIZE) -> list[tuple[float, float, float]]:
    """Blender 색표 이미지용 표(가운데 값으로 표본)."""
    return [sample(name, (i + 0.5) / size) for i in range(size)]


def element_color(z: int) -> str:
    """원소 색(Jmol CPK)."""
    return ELEMENT_COLORS.get(int(z), UNKNOWN_ELEMENT)


def ball_radius(z: int) -> float:
    """공-막대 모형 공 크기(Å, 보기용) — 화면 ballRadius 와 같다."""
    if z == 1:
        return 0.2
    if z <= 10:
        return 0.3
    return 0.38
