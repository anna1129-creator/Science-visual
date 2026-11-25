"use client";

import { useState } from "react";
import { Badge, Button, Field, Notice, Select, TextInput } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { AiFeature, FeatureState, PolicyLevel, Publication } from "@/lib/api/types";
import { formatDate } from "@/lib/format";
import { emptyPublication } from "../state/defaults";
import { useEditor } from "../state/store";
import { ApprovalDialog } from "./ApprovalDialog";
import { usePublicationCheck, useVenueCatalog, venueTextKey, withApproval, withoutApproval } from "./publication";

const LEVEL_TONE: Record<PolicyLevel, "ok" | "warn" | "err" | "muted"> = {
  allowed: "ok",
  disclosure: "ok",
  permission: "warn",
  unknown: "warn",
  prohibited: "err",
};
const STATE_TONE = { open: "info", confirmed: "accent", locked: "err" } as const;

/** 제출처 규정: 제출처 고르기 · 기능마다 상태 · 원문 인용 · 확인 · 공개 문구 초안. 기본 열림, 금지만 잠금. */
export function PublicationPanel() {
  const { t, tCode } = useI18n();
  const publication = useEditor((s) => s.scene.publication) ?? emptyPublication();
  const edit = useEditor((s) => s.edit);
  const catalog = useVenueCatalog();
  const confirmed = [...new Set(publication.approvals.map((a) => a.feature))];
  const { check, error } = usePublicationCheck(publication, confirmed);
  const [asking, setAsking] = useState<FeatureState | null>(null);
  const setPublication = (next: Publication) => edit((s) => ({ ...s, publication: next }));

  if (!catalog || !check) {
    return <p className="p-3 text-[12px] text-muted">{error ? t("publication.loadFailed") : t("common.loading")}</p>;
  }
  const entry = check.entry;
  const noteKey = venueTextKey("venueNote", check.venue);
  const whereKey = venueTextKey("venueWhere", check.venue);
  const note = entry.note ? (noteKey ? tCode(noteKey.prefix, noteKey.code) : entry.note) : null;
  const where = whereKey ? tCode(whereKey.prefix, whereKey.code) : entry.disclosure;
  const disclosures = check.disclosures.filter((d) => check.features.find((f) => f.feature === d.feature)?.state === "confirmed");
  const custom = publication.custom ?? { name: "", url: null, disclosure: null, levels: {} };

  return (
    <div className="flex flex-col gap-2 p-3 text-[12px]">
      <Field label={t("publication.venue")}>
        <Select
          value={publication.venue ?? ""}
          onChange={(e) => {
            const venue = e.target.value || null;
            setPublication({ ...publication, venue, custom: venue === "custom" ? (publication.custom ?? { ...custom, name: t("publication.customName") }) : publication.custom });
          }}
        >
          <option value="">{t("publication.undecided")}</option>
          {catalog.venues.map((v) => (
            <option key={v.id} value={v.id}>
              {v.name}
            </option>
          ))}
          <option value="custom">{t("publication.custom")}</option>
        </Select>
      </Field>

      <div className="flex flex-col gap-1 rounded border border-line p-2">
        <div className="flex flex-wrap items-center gap-1">
          <span className="font-medium">{check.venue ? entry.name : t("publication.undecided")}</span>
          <Badge tone={entry.verification === "official" ? "ok" : "warn"}>{tCode("publication.verification", entry.verification)}</Badge>
        </div>
        {entry.url ? (
          <a className="break-all text-accent underline" href={entry.url} target="_blank" rel="noreferrer">
            {entry.url}
          </a>
        ) : null}
        <span className="text-muted">{t("publication.checkedOn", { date: catalog.policy_version })}</span>
        {note ? <span className="text-muted">{note}</span> : null}
        {check.venue === null ? <span className="text-muted">{t("publication.undecidedHelp")}</span> : null}
      </div>
      <Notice tone="info">{t("publication.journalWarning")}</Notice>
      <p className="text-[11px] text-muted">{t("publication.appRule")}</p>

      {publication.venue === "custom" ? (
        <div className="flex flex-col gap-1.5 rounded border border-line p-2">
          <Field label={t("publication.customNameLabel")}>
            <TextInput value={custom.name} maxLength={200} onChange={(e) => setPublication({ ...publication, custom: { ...custom, name: e.target.value || " " } })} />
          </Field>
          <Field label={t("publication.customUrl")}>
            <TextInput value={custom.url ?? ""} maxLength={500} onChange={(e) => setPublication({ ...publication, custom: { ...custom, url: e.target.value || null } })} />
          </Field>
          {catalog.features.map((f) => (
            <Field key={f} label={tCode("publication.feature", f)}>
              <Select
                value={custom.levels[f] ?? "unknown"}
                onChange={(e) => setPublication({ ...publication, custom: { ...custom, levels: { ...custom.levels, [f]: e.target.value as PolicyLevel } } })}
              >
                {catalog.levels.map((l) => (
                  <option key={l} value={l}>
                    {tCode("publication.level", l)}
                  </option>
                ))}
              </Select>
            </Field>
          ))}
        </div>
      ) : null}

      <ul className="flex flex-col gap-1.5">
        {check.features.map((state) => (
          <FeatureRow
            key={state.feature}
            state={state}
            quotes={entry.quotes.filter((q) => q.features.includes(state.feature as AiFeature)).length}
            onAsk={() => setAsking(state)}
            onRevoke={() => setPublication(withoutApproval(publication, state))}
          />
        ))}
      </ul>

      {disclosures.length ? (
        <div className="flex flex-col gap-1 rounded border border-line p-2">
          <span className="font-medium">
            {t("publication.disclosures")} <span className="font-normal text-muted">{t("publication.paperLanguage")}</span>
          </span>
          {disclosures.map((d) => (
            <div key={d.feature} className="flex flex-col gap-0.5">
              <span className="text-muted">{tCode("publication.feature", d.feature)}</span>
              <code className="rounded bg-bg px-1.5 py-1 font-mono text-[11px] break-words">{d.text}</code>
            </div>
          ))}
          {where ? (
            <span className="text-muted">
              {t("publication.where")}: {where}
            </span>
          ) : null}
        </div>
      ) : null}

      {asking ? (
        <ApprovalDialog
          state={asking}
          entry={entry}
          onClose={() => setAsking(null)}
          onApprove={(approval) => {
            setPublication(withApproval(publication, approval));
            setAsking(null);
          }}
        />
      ) : null}
    </div>
  );
}

function FeatureRow({ state, quotes, onAsk, onRevoke }: { state: FeatureState; quotes: number; onAsk: () => void; onRevoke: () => void }) {
  const { t, tCode, locale } = useI18n();
  return (
    <li className="flex flex-col gap-1 rounded border border-line p-2">
      <div className="flex flex-wrap items-center gap-1">
        <span className="font-medium">{tCode("publication.feature", state.feature)}</span>
        <Badge tone={LEVEL_TONE[state.level]}>{tCode("publication.level", state.level)}</Badge>
        <Badge tone={STATE_TONE[state.state]}>{tCode("publication.state", state.state)}</Badge>
        {quotes ? <span className="text-[11px] text-muted">{t("publication.quoteCount", { count: quotes })}</span> : null}
      </div>
      <span className="text-[11px] text-muted">{tCode("publication.featureHelp", state.feature)}</span>
      {state.approval ? (
        <span className="text-[11px] text-muted">
          {t("publication.confirmedAt", { date: formatDate(state.approval.approved_at, locale) })}
          {state.approval.note ? ` · ${state.approval.note}` : ""}
        </span>
      ) : null}
      <div className="flex gap-1">
        {state.state === "confirmed" ? (
          <Button variant="ghost" onClick={onRevoke}>
            {t("publication.revoke")}
          </Button>
        ) : (
          <Button variant={state.state === "locked" ? "danger" : "default"} onClick={onAsk}>
            {state.state === "locked" ? t("publication.unlock") : t("publication.ask")}
          </Button>
        )}
      </div>
    </li>
  );
}
