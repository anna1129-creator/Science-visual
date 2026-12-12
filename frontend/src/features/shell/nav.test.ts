import { describe, expect, it } from "vitest";
import { activeKey, isWay, MAIN_TABS, VIDEO_WAYS, wayHref } from "./nav";

describe("navigation", () => {
  it("큰 칸은 영상과 이미지 둘뿐이다", () => {
    expect(MAIN_TABS.map((n) => n.key)).toEqual(["video", "image"]);
  });

  it("예전 메뉴의 영상 쪽 기능은 모두 영상 칸 안에서 고를 수 있다", () => {
    expect([...VIDEO_WAYS].sort()).toEqual(["animation", "dataviz", "molecular", "paper", "simulation"]);
    expect(VIDEO_WAYS.map(wayHref).slice(0, 2)).toEqual(["/paper", "/studio?mode=animation"]);
    expect([isWay("paper"), isWay("dataviz"), isWay("medical"), isWay(null)]).toEqual([true, true, false, false]);
  });

  it("지금 주소에 맞는 칸이 켜진다", () => {
    for (const path of ["/video", "/paper", "/studio", "/projects/4"]) expect(activeKey(path)).toBe("video");
    for (const path of ["/figure", "/figure/3", "/figure/image/7"]) expect(activeKey(path)).toBe("image");
    expect(["/", "/projects", "/render", "/costs", "/settings", "/elsewhere"].map((p) => activeKey(p))).toEqual(["", "projects", "render", "costs", "settings", ""]);
  });
});
