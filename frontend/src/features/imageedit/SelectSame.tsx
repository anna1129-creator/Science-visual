"use client";

import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import { sameAs, type SameHow } from "./pick";
import { Popup } from "./Popup";
import type { Layer } from "./types";

const HOWS: SameHow[] = ["both", "color", "kind", "textSize"];

/** "같은 것 모두 고르기": 고른 요소와 색 · 종류 · 글자 크기가 같은 것을 한 번에. 몇 개인지 먼저 보여 준다. */
export function SelectSame({ layers, selected, onSelect }: { layers: Layer[]; selected: Layer[]; onSelect: (ids: string[]) => void }) {
  const { t } = useI18n();
  return (
    <Popup button={<>{t("ie.same")} ▾</>} title={t("ie.sameHelp")} className="flex w-60 flex-col py-1" buttonClass="h-6 shrink-0 rounded border border-line px-1.5 text-muted hover:text-ink">
      {(close) => HOWS.map((how) => ({ how, ids: sameAs(layers, selected, how) })).filter((o) => o.ids.length > 0).map((o) => (
        <button key={o.how} type="button" className="flex items-center gap-2 px-2.5 py-1 text-left hover:bg-panel-2" onClick={() => { onSelect(o.ids); close(); }}>
          {t(`ie.same.${o.how}` as MessageKey)}<span className="num ml-auto text-muted">{o.ids.length}</span>
        </button>
      ))}
    </Popup>
  );
}
