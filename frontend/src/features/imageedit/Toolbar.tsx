"use client";

import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import type { Tool } from "./Stage";
import { ToolIcon } from "./ToolIcon";

export const GROUPS: { key: "draw" | "image" | "partial"; tools: Tool[] }[] = [
  { key: "draw", tools: ["select", "hand", "text", "label", "arrow", "line", "rect", "ellipse", "shape", "pen", "scale_bar", "inset"] },
  { key: "image", tools: ["crop", "measure", "eyedropper"] },
  { key: "partial", tools: ["region_adjust", "erase", "clone"] },
];
export const PARTIAL_TOOLS = GROUPS[2].tools;
export const KEYS: Partial<Record<string, Tool>> = { v: "select", h: "hand", t: "text", a: "arrow", l: "line", r: "rect", e: "ellipse", c: "crop", i: "eyedropper", z: "inset", u: "shape", p: "pen" };
export const SHORTCUT = Object.fromEntries(Object.entries(KEYS).map(([k, v]) => [v, k.toUpperCase()])) as Partial<Record<Tool, string>>;

/** 왼쪽 도구 막대(포토샵처럼 아이콘만, 이름 · 단축키 · 설명은 마우스를 올리면). */
export function Toolbar({ tool, locked, color, onTool, onColor, onHelp }: {
  tool: Tool;
  locked: boolean;
  color: string;
  onTool: (tool: Tool) => void;
  onColor: (color: string) => void;
  onHelp: () => void;
}) {
  const { t } = useI18n();
  return (
    <aside className="flex w-11 shrink-0 flex-col items-center gap-0.5 overflow-y-auto overflow-x-hidden border-r border-line bg-panel py-1.5">
      {GROUPS.map((g, gi) => (
        <div key={g.key} className={`flex flex-col items-center gap-0.5 ${gi ? "mt-1 border-t border-line pt-1.5" : ""}`}>
          {g.tools.map((k) => {
            const off = g.key === "partial" && locked;
            const name = t(`ie.tool.${k}` as MessageKey);
            const help = off ? t("ie.lockedTool") : t(`ie.toolHelp.${k}` as MessageKey);
            return (
              <button key={k} type="button" disabled={off} aria-label={name} aria-pressed={tool === k}
                title={`${name}${SHORTCUT[k] ? ` (${SHORTCUT[k]})` : ""}\n${help}`}
                onClick={() => onTool(k)}
                className={`relative flex h-8 w-8 items-center justify-center rounded disabled:cursor-not-allowed disabled:opacity-30 ${tool === k ? "bg-accent/25 text-ink ring-1 ring-accent" : "text-muted hover:bg-panel-2 hover:text-ink"}`}>
                <ToolIcon tool={k} />
                {off ? <span className="absolute -right-0.5 -top-0.5 text-[9px]">🔒</span> : null}
              </button>
            );
          })}
        </div>
      ))}
      <div className="mt-auto flex flex-col items-center gap-1.5 pb-2 pt-2">
        <label title={t("ie.drawColor")} className="relative h-7 w-7 cursor-pointer rounded border-2 border-ink/70" style={{ background: color }}>
          <input type="color" aria-label={t("ie.drawColor")} value={color} onChange={(e) => onColor(e.target.value)} className="absolute inset-0 cursor-pointer opacity-0" />
        </label>
        <button type="button" onClick={onHelp} title={t("ie.shortcutsTitle")} aria-label={t("ie.shortcutsTitle")}
          className="h-7 w-7 rounded-full border border-line text-[12px] text-muted hover:text-ink">?</button>
      </div>
    </aside>
  );
}
