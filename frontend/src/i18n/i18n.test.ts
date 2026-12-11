import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { CATALOG } from "./catalog";
import { en } from "./locales/en";
import { dynamicKey, fill, isLocale, LOCALES, paramText, pickLocale, placeholders } from "./messages";

const BACKEND = path.resolve(__dirname, "../../../backend/app");

function pythonFiles(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const full = path.join(dir, name);
    if (statSync(full).isDirectory()) return name === "__pycache__" ? [] : pythonFiles(full);
    return name.endsWith(".py") ? [full] : [];
  });
}

/** 서버 코드에서 화면으로 가는 코드 모으기. */
function backendCodes() {
  const source = pythonFiles(BACKEND).map((f) => readFileSync(f, "utf8")).join("\n");
  const grab = (re: RegExp) => new Set([...source.matchAll(re)].map((m) => m[1]));
  return {
    issues: new Set([
      ...grab(/DataError\("([a-z_]+)"/g),
      ...grab(/issues\.(?:warning|info)\("([a-z_]+)"/g),
      ...grab(/\.add\(\s*"(?:error|warning|info)",\s*"([a-z_]+)"/g),
      ...grab(/\.issue\(\s*"(?:error|warning|info)",\s*"([a-z_]+)"/g),
      ...grab(/"code": "([a-z_]+)"/g),
    ]),
    errors: grab(/api_error\(\s*\d+,\s*"([a-z_]+)"/g),
    events: grab(/add_event\(\s*session,\s*[\w.]+,\s*"([a-z_]+)"/g),
  };
}

describe("locales", () => {
  const keys = Object.keys(en).sort();

  it.each(LOCALES.map((l) => l.code))("%s has exactly the English keys", (code) => {
    expect(Object.keys(CATALOG[code]).sort()).toEqual(keys);
  });

  it.each(LOCALES.map((l) => l.code))("%s has no empty text", (code) => {
    const empty = Object.entries(CATALOG[code]).filter(([, v]) => !v.trim());
    expect(empty).toEqual([]);
  });

  it.each(LOCALES.map((l) => l.code))("%s keeps the same {placeholders}", (code) => {
    const wrong = keys.filter((k) => placeholders(CATALOG[code][k as keyof typeof en]).join() !== placeholders(en[k as keyof typeof en]).join());
    expect(wrong).toEqual([]);
  });

  it("names every language in its own script", () => {
    expect(LOCALES.map((l) => l.label)).toEqual(["English", "한국어"]);
  });

  it("product name is never translated", () => {
    for (const code of Object.keys(CATALOG) as (keyof typeof CATALOG)[]) expect(CATALOG[code]["app.name"]).toBe("Science Visual Studio");
  });
});

describe("server codes are translated", () => {
  const codes = backendCodes();

  it("finds codes in the backend", () => {
    expect(codes.issues.size).toBeGreaterThan(30);
    expect(codes.errors.size).toBeGreaterThan(15);
    expect(codes.events.size).toBeGreaterThan(5);
  });

  it("every validation issue code", () => {
    const missing = [...codes.issues].filter((c) => !dynamicKey(en, "issue", c));
    expect(missing).toEqual([]);
  });

  it("every API error code", () => {
    const missing = [...codes.errors].filter((c) => !dynamicKey(en, "error", c));
    expect(missing).toEqual([]);
  });

  it("every history event", () => {
    const missing = [...codes.events].filter((c) => !dynamicKey(en, "event", c));
    expect(missing).toEqual([]);
  });
});

describe("fill", () => {
  it("replaces placeholders", () => {
    expect(fill("Hello {name}", { name: "Ada" })).toBe("Hello Ada");
  });

  it("keeps unknown placeholders visible", () => {
    expect(fill("{a} and {b}", { a: 1 })).toBe("1 and {b}");
  });

  it("joins lists and shows null as a dash", () => {
    expect(paramText(["vtk", "csv"])).toBe("vtk, csv");
    expect(paramText(null)).toBe("—");
    expect(fill("{x}", { x: 0 })).toBe("0");
  });

  it("does not translate data values", () => {
    expect(fill(CATALOG.ko["issue.values_nan"], { key: "point:pressure", count: 3 })).toContain("point:pressure");
  });
});

describe("helpers", () => {
  it("pickLocale follows the saved choice, then the browser language", () => {
    expect(pickLocale("en", ["ko-KR"])).toBe("en");
    expect(pickLocale(null, ["ko-KR", "en-US"])).toBe("ko");
    // 목록에서 뺀 일본어 · 중국어: 예전에 고른 값이 남아 있어도 다음 브라우저 언어로
    expect(pickLocale("ja", ["ko-KR"])).toBe("ko");
    expect(pickLocale(null, ["zh-TW", "en-US"])).toBe("en");
    expect(pickLocale("xx", ["en-GB"])).toBe("en");
    expect(pickLocale(null, ["fr-FR"])).toBe("en");
    expect(pickLocale(null, [])).toBe("en");
  });

  it("isLocale", () => {
    expect(isLocale("ko")).toBe(true);
    expect(isLocale("zh-CN")).toBe(false);
    expect(isLocale("ja")).toBe(false);
    expect(isLocale("fr")).toBe(false);
    expect(isLocale(null)).toBe(false);
  });

  it("dynamicKey only for known codes", () => {
    expect(dynamicKey(en, "issue", "csv_empty")).toBe("issue.csv_empty");
    expect(dynamicKey(en, "issue", "nope")).toBeNull();
  });

  it("placeholders sorted", () => {
    expect(placeholders("{b} {a} {b}")).toEqual(["a", "b", "b"]);
  });
});
