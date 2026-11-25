import { describe, expect, it } from "vitest";
import type { FeatureState, Scene } from "@/lib/api/types";
import { emptyPublication, normalizeScene } from "../state/defaults";
import { answersComplete, makeApproval, withApproval, withoutApproval } from "./publication";

const base = { approval: null, venue: "acs", policy: "2026-11-25" } as const;
const open: FeatureState = { ...base, feature: "ai_cover", level: "disclosure", state: "open", requires: "read" };
const check: FeatureState = { ...base, feature: "ai_processing", level: "permission", state: "open", requires: "checked_rules" };
const locked: FeatureState = { ...base, feature: "ai_graphical_abstract", level: "prohibited", state: "locked", requires: "written_permission" };
const none = { read: false, checked_rules: false, written_permission: false, note: "" };

describe("publication confirmation", () => {
  it("asks more for stricter levels", () => {
    expect(answersComplete(open, none)).toBe(false);
    expect(answersComplete(open, { ...none, read: true })).toBe(true);
    expect(answersComplete(check, { ...none, read: true })).toBe(false);
    expect(answersComplete(check, { ...none, read: true, checked_rules: true })).toBe(true);
    expect(answersComplete(locked, { ...none, read: true, written_permission: true })).toBe(false);
    expect(answersComplete(locked, { ...none, read: true, written_permission: true, note: "  " })).toBe(false);
    expect(answersComplete(locked, { ...none, read: true, written_permission: true, note: "editor mail 2026-11-20" })).toBe(true);
  });

  it("records the venue, level and policy version with the answer", () => {
    const approval = makeApproval(check, { ...none, read: true, checked_rules: true, note: " guide checked " }, new Date("2026-11-25T01:02:03Z"));
    expect(approval).toEqual({
      feature: "ai_processing",
      venue: "acs",
      level: "permission",
      policy: "2026-11-25",
      read: true,
      checked_rules: true,
      written_permission: false,
      note: "guide checked",
      approved_at: "2026-11-25T01:02:03.000Z",
    });
  });

  it("keeps history and withdraws only the current venue's confirmation", () => {
    const a = makeApproval(open, { ...none, read: true });
    const other = { ...a, venue: "ieee" };
    const added = withApproval(withApproval(emptyPublication(), other), a);
    expect(added.approvals).toHaveLength(2);
    const removed = withoutApproval(added, { ...open, state: "confirmed", approval: a });
    expect(removed.approvals).toEqual([other]);
  });

  it("old scenes get an undecided venue", () => {
    const old = { version: 1, objects: [], view: {}, section: {}, camera: null } as unknown as Scene;
    expect(normalizeScene(old).publication).toEqual({ venue: null, custom: null, approvals: [] });
  });
});
