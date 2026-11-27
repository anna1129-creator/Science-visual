import { describe, expect, it } from "vitest";
import { activeKey, NAV_ITEMS } from "./nav";

describe("navigation", () => {
  it("has the ten main menu items of the spec in order", () => {
    expect(NAV_ITEMS.map((n) => n.key)).toEqual([
      "dashboard",
      "projects",
      "paper",
      "costs",
      "simulation",
      "dataviz",
      "molecular",
      "medical",
      "animation",
      "figure",
      "render",
      "settings",
    ]);
  });

  it("features that are not built have no link", () => {
    const linked = NAV_ITEMS.filter((n) => n.href).map((n) => n.key);
    expect(linked).toEqual(["dashboard", "projects", "paper", "costs", "simulation", "dataviz", "molecular", "animation", "figure", "render", "settings"]);
  });

  it("marks the active item", () => {
    expect(activeKey("/")).toBe("dashboard");
    expect(activeKey("/projects")).toBe("projects");
    expect(activeKey("/projects/4")).toBe("dataviz");
    expect(activeKey("/studio")).toBe("dataviz");
    expect(activeKey("/settings")).toBe("settings");
    expect(activeKey("/render")).toBe("render");
    expect(activeKey("/figure/3")).toBe("figure");
    expect(activeKey("/elsewhere")).toBe("");
    expect(activeKey("/projects/4", "animation")).toBe("animation");
    expect(activeKey("/studio", "simulation")).toBe("simulation");
    expect(activeKey("/projects/7", "molecular")).toBe("molecular");
  });
});
