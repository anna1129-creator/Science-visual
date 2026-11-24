import type { Annotation, FigurePanel, FigureSpec } from "@/lib/api/types";

/** 서버 FigureSpec 기본값과 같은 빈 패널. */
export function emptyPanel(index: number): FigurePanel {
  return {
    id: `p${index + 1}`,
    label: "",
    title: "",
    source: { kind: "empty", render_id: null, asset_id: null, pixel_size: null, unit: null },
    colorbar: { show: false, object_id: null, label: null, orientation: "vertical" },
    scale_bar: { show: false, length: 1, unit: "", position: "lower right", color: "#ffffff" },
    annotations: [],
    x_label: "",
    y_label: "",
  };
}

/** 칸 수에 맞춰 패널을 늘리거나 줄인다. 줄일 때 내용이 있는 패널을 버려야 하면 바꾸지 않는다(null). */
export function fitPanels(spec: FigureSpec, rows: number, cols: number): FigureSpec | null {
  const cells = rows * cols;
  const panels = [...spec.panels];
  while (panels.length < cells) {
    let index = panels.length;
    while (panels.some((p) => p.id === `p${index + 1}`)) index += 1;
    panels.push(emptyPanel(index));
  }
  const dropped = panels.slice(cells);
  if (dropped.some((p) => p.source.kind !== "empty" || p.annotations.length || p.title)) return null;
  return { ...spec, rows, cols, panels: panels.slice(0, cells) };
}

/** 미리 보기 클릭 위치(그림 비율) → 패널 안 비율. 패널 밖이면 null. */
export function toPanel(box: [number, number, number, number], fx: number, fy: number): { x: number; y: number } | null {
  const [x0, y0, x1, y1] = box;
  if (fx < x0 || fx > x1 || fy < y0 || fy > y1) return null;
  const clamp = (v: number) => Math.min(1, Math.max(0, v));
  return { x: clamp((fx - x0) / (x1 - x0)), y: clamp((fy - y0) / (y1 - y0)) };
}

export function annotation(kind: Annotation["kind"], x: number, y: number, end?: { x: number; y: number }): Annotation {
  return { kind, x, y, x2: end ? end.x : null, y2: end ? end.y : null, text: "", color: "#ffffff" };
}
