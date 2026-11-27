"use client";

import { useI18n } from "@/i18n/I18nProvider";
import type { ChiralStructure } from "@/lib/api/types";

const n = (c: ChiralStructure, k: string) => Number(c[k]) || 0;

/**
 * 구조 그림(옆모습): 칸 이름이 모형의 어디인지 지금 값과 함께 보여 준다. 나노입자 나선만(다른 모형은 그리지 않음).
 * 비율은 지금 값 그대로(지지대 · 반지름 · 피치 · 입자 지름).
 */
export function ModelDiagram({ structure }: { structure: ChiralStructure }) {
  const { t } = useI18n();
  if (structure.model !== "particle_helix") return null;
  const R = n(structure, "helix_radius");
  const p = n(structure, "pitch");
  const d = n(structure, "particle_diameter");
  const s = n(structure, "scaffold_diameter");
  const count = Math.max(1, Math.round(n(structure, "count")));
  const turns = n(structure, "turns") || 1;
  const height = p * turns;
  const W = 260;
  const H = 230;
  const span = Math.max(2 * R + d, height + d, 1);
  const k = 150 / span; // nm → 화면
  const cx = 110;
  const top = 30;
  const y = (z: number) => top + (height - z) * k + (d * k) / 2;
  const left = structure.handedness === "left";
  const balls = Array.from({ length: count }, (_, i) => {
    const theta = (2 * Math.PI * turns * i) / Math.max(1, count - 1 || 1);
    const z = count > 1 ? (height * i) / (count - 1) : height / 2;
    const x = R * Math.cos(theta) * (left ? -1 : 1);
    return { x: cx + x * k, y: y(z), front: Math.sin(theta) >= 0 };
  });
  const label = (x1: number, y1: number, x2: number, y2: number, text: string, tx: number, ty: number) => (
    <g>
      <line x1={x1} y1={y1} x2={x2} y2={y2} stroke="#f2a65a" strokeWidth={1.5} markerStart="url(#a)" markerEnd="url(#a)" />
      <text x={tx} y={ty} fontSize={10} fill="currentColor">{text}</text>
    </g>
  );
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="mx-2 my-1 w-[calc(100%-1rem)] rounded border border-line text-ink" role="img" aria-label={t("diagram.title")}>
      <defs>
        <marker id="a" viewBox="0 0 10 10" refX="5" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse">
          <path d="M0 0 L10 5 L0 10 z" fill="#f2a65a" />
        </marker>
      </defs>
      {s > 0 ? <rect x={cx - (s * k) / 2} y={y(height) - (d * k) / 2} width={s * k} height={height * k + d * k} fill="#8b95a5" opacity={0.55} rx={2} /> : null}
      {balls.filter((b) => !b.front).map((b, i) => <circle key={`b${i}`} cx={b.x} cy={b.y} r={(d * k) / 2} fill="#d4af37" opacity={0.45} />)}
      {balls.filter((b) => b.front).map((b, i) => <circle key={`f${i}`} cx={b.x} cy={b.y} r={(d * k) / 2} fill="#d4af37" />)}
      {s > 0 ? label(cx - (s * k) / 2, H - 12, cx + (s * k) / 2, H - 12, `${t("chiral.field.scaffold_diameter").split(" (")[0]} ${s} nm`, cx - 40, H - 16) : null}
      {label(cx, top - 14, cx + R * k, top - 14, `${t("chiral.field.helix_radius")} ${R} nm`, cx + 4, top - 18)}
      {label(cx + R * k + d * k + 8, y(0), cx + R * k + d * k + 8, y(Math.min(p, height)), `${t("chiral.field.pitch")} ${p} nm`, cx + R * k + d * k + 12, (y(0) + y(Math.min(p, height))) / 2)}
      {balls[0] ? label(balls[0].x - (d * k) / 2, balls[0].y + (d * k) / 2 + 8, balls[0].x + (d * k) / 2, balls[0].y + (d * k) / 2 + 8, `${t("chiral.field.particle_diameter")} ${d} nm`, balls[0].x - 30, balls[0].y + (d * k) / 2 + 20) : null}
      <text x={6} y={H - 4} fontSize={9} fill="currentColor" opacity={0.7}>{t("diagram.axisNote")}</text>
    </svg>
  );
}
