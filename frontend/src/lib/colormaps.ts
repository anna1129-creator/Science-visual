import type { ColorMapName } from "@/lib/api/types";

/** matplotlib · Moreland 색 지도 표본(균등 간격). 사이는 선형 보간. */
export const COLOR_MAP_STOPS: Record<ColorMapName, string[]> = {
  viridis: ["#440154", "#482475", "#414487", "#355f8d", "#2a788e", "#21918c", "#22a884", "#44bf70", "#7ad151", "#bddf26", "#fde725"],
  plasma: ["#0d0887", "#41049d", "#6a00a8", "#8f0da4", "#b12a90", "#cc4778", "#e16462", "#f2844b", "#fca636", "#fcce25", "#f0f921"],
  inferno: ["#000004", "#160b39", "#420a68", "#6a176e", "#932667", "#bc3754", "#dd513a", "#f37819", "#fca50a", "#f6d746", "#fcffa4"],
  cividis: ["#00224e", "#123570", "#3b496c", "#575d6d", "#707173", "#8a8779", "#a69d75", "#c4b56c", "#e4cf5b", "#fee838"],
  coolwarm: ["#3b4cc0", "#5977e3", "#7b9ff9", "#9ebeff", "#c0d4f5", "#dddcdc", "#f2cbb7", "#f7ac8e", "#ee8468", "#d65244", "#b40426"],
  grayscale: ["#000000", "#ffffff"],
};

/** 값이 없을 때(NaN) 색. 어느 색 지도에도 없는 회색. */
export const NAN_COLOR: [number, number, number] = [0.5, 0.5, 0.5];

type RGB = [number, number, number];

/** "#rrggbb" → 0~1 RGB. */
export function hexToRgb(hex: string): RGB {
  const n = Number.parseInt(hex.slice(1), 16);
  return [((n >> 16) & 255) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255];
}

const PARSED: Record<string, RGB[]> = {};

function stops(name: ColorMapName): RGB[] {
  PARSED[name] ??= COLOR_MAP_STOPS[name].map(hexToRgb);
  return PARSED[name];
}

/** 0~1 위치의 색. 밖은 끝 색. */
export function sample(name: ColorMapName, t: number): RGB {
  const list = stops(name);
  const x = Math.min(1, Math.max(0, Number.isFinite(t) ? t : 0)) * (list.length - 1);
  const i = Math.min(list.length - 2, Math.floor(x));
  const f = x - i;
  const a = list[i];
  const b = list[i + 1];
  return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f];
}

/** 값 배열 → RGB 배열. NaN 은 NAN_COLOR, 범위 밖은 끝 색. 범위 밖 · NaN 개수도 센다. */
export function colorize(
  values: Float32Array,
  name: ColorMapName,
  min: number,
  max: number,
): { colors: Float32Array; nan: number; outside: number } {
  const colors = new Float32Array(values.length * 3);
  const span = max - min;
  let nan = 0;
  let outside = 0;
  for (let i = 0; i < values.length; i += 1) {
    const v = values[i];
    let rgb: RGB;
    if (Number.isNaN(v)) {
      rgb = NAN_COLOR;
      nan += 1;
    } else {
      if (v < min || v > max) outside += 1;
      rgb = sample(name, span > 0 ? (v - min) / span : 0.5);
    }
    colors[i * 3] = rgb[0];
    colors[i * 3 + 1] = rgb[1];
    colors[i * 3 + 2] = rgb[2];
  }
  return { colors, nan, outside };
}

/** 색 막대용 CSS 그라디언트. */
export function cssGradient(name: ColorMapName, direction = "to top"): string {
  const list = COLOR_MAP_STOPS[name];
  const parts = list.map((hex, i) => `${hex} ${((i / (list.length - 1)) * 100).toFixed(1)}%`);
  return `linear-gradient(${direction}, ${parts.join(", ")})`;
}
