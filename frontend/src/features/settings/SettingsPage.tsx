"use client";

import { Field, KeyValues, Notice, Panel, Select } from "@/components/ui";
import { useTheme, type Theme } from "@/features/shell/ThemeProvider";
import { useI18n } from "@/i18n/I18nProvider";
import { LOCALES, type Locale } from "@/i18n/messages";
import { API_URL } from "@/lib/api/client";
import { system } from "@/lib/api/endpoints";
import { formatCount } from "@/lib/format";
import { useAsync } from "@/lib/useAsync";

/** 설정: 언어 · 테마 · 서버 정보. */
export function SettingsPage() {
  const { t, tError, locale, setLocale } = useI18n();
  const { theme, setTheme } = useTheme();
  const caps = useAsync(() => system.capabilities());
  const limits = caps.data?.limits;

  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-4 p-4">
      <h1 className="text-lg font-semibold">{t("settings.title")}</h1>
      <Panel title={t("settings.language")} className="rounded border">
        <div className="flex flex-col gap-3 p-3">
          <Field label={t("settings.language")} hint={t("settings.languageHelp")}>
            <Select value={locale} onChange={(e) => setLocale(e.target.value as Locale)}>
              {LOCALES.map((l) => (
                <option key={l.code} value={l.code}>
                  {l.label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label={t("settings.theme")}>
            <Select value={theme} onChange={(e) => setTheme(e.target.value as Theme)}>
              <option value="dark">{t("theme.dark")}</option>
              <option value="light">{t("theme.light")}</option>
            </Select>
          </Field>
        </div>
      </Panel>
      <Panel title={t("settings.server")} className="rounded border">
        <div className="flex flex-col gap-3 p-3">
          {caps.error ? <Notice tone="error">{tError(caps.error)}</Notice> : null}
          <KeyValues
            rows={[
              [t("settings.apiUrl"), <code key="u">{API_URL}</code>],
              [t("settings.maxUpload"), limits ? `${limits.max_upload_mb} MB` : "—"],
              [t("settings.maxPoints"), limits ? formatCount(limits.max_display_points) : "—"],
              [t("settings.maxTriangles"), limits ? formatCount(limits.max_display_triangles) : "—"],
            ]}
          />
        </div>
      </Panel>
    </div>
  );
}
