/** SVG 그림 → PNG(브라우저가 그림, 바깥 라이브러리 없음). 긴 변을 LONG_SIDE 픽셀로 맞춰 논문용 해상도로. */
export const LONG_SIDE = 3000;

/** SVG 글의 크기: width · height(px · pt · mm · cm · in), 없으면 viewBox. */
export function svgSize(text: string): { width: number; height: number } | null {
  const doc = new DOMParser().parseFromString(text, "image/svg+xml");
  const svg = doc.documentElement;
  if (!svg || svg.nodeName.toLowerCase() !== "svg") return null;
  const unit: Record<string, number> = { "": 1, px: 1, pt: 96 / 72, pc: 16, mm: 96 / 25.4, cm: 96 / 2.54, in: 96 };
  const len = (v: string | null) => {
    const m = v?.trim().match(/^([\d.]+)\s*(px|pt|pc|mm|cm|in)?$/);
    return m ? Number(m[1]) * unit[m[2] ?? ""] : null;
  };
  const box = svg.getAttribute("viewBox")?.trim().split(/[\s,]+/).map(Number);
  const w = len(svg.getAttribute("width")) ?? (box && box.length === 4 ? box[2] : null);
  const h = len(svg.getAttribute("height")) ?? (box && box.length === 4 ? box[3] : null);
  return w && h && w > 0 && h > 0 ? { width: w, height: h } : null;
}

export async function rasterizeSvg(file: File): Promise<File> {
  const text = await file.text();
  const size = svgSize(text);
  if (!size) throw new Error("svg_size_unknown");
  const scale = LONG_SIDE / Math.max(size.width, size.height);
  const width = Math.round(size.width * scale);
  const height = Math.round(size.height * scale);
  // 크기를 정해 다시 그리게(일부 SVG 는 width/height 가 없으면 300×150 으로 그려짐)
  const doc = new DOMParser().parseFromString(text, "image/svg+xml");
  doc.documentElement.setAttribute("width", String(width));
  doc.documentElement.setAttribute("height", String(height));
  if (!doc.documentElement.getAttribute("viewBox")) doc.documentElement.setAttribute("viewBox", `0 0 ${size.width} ${size.height}`);
  const url = URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(doc)], { type: "image/svg+xml" }));
  try {
    const img = new Image();
    img.decoding = "async";
    img.src = url;
    await img.decode();
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext("2d")!;
    ctx.fillStyle = "#ffffff"; // 투명 배경은 흰 종이로(논문 그림)
    ctx.fillRect(0, 0, width, height);
    ctx.drawImage(img, 0, 0, width, height);
    const blob = await new Promise<Blob>((ok, fail) => canvas.toBlob((b) => (b ? ok(b) : fail(new Error("svg_render"))), "image/png"));
    return new File([blob], file.name.replace(/\.svg$/i, "") + ".png", { type: "image/png" });
  } finally {
    URL.revokeObjectURL(url);
  }
}
