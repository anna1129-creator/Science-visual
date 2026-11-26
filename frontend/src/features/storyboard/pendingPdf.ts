/** 다른 화면(새 프로젝트 · 데이터 업로드)에서 고른 논문 PDF 를 논문 → 영상 화면으로 넘기는 자리(같은 탭 안 이동 동안만 기억). */
let pending: File | null = null;

export function setPendingPdf(file: File): void {
  pending = file;
}

export function takePendingPdf(): File | null {
  const file = pending;
  pending = null;
  return file;
}

export function isPdf(file: File): boolean {
  return file.type === "application/pdf" || /\.pdf$/i.test(file.name);
}
