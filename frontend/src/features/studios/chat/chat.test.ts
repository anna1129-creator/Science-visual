import { describe, expect, it } from "vitest";
import type { Animation, Scene, SceneObject } from "@/lib/api/types";
import { objectAt } from "@/features/editor/animation/evaluate";
import { recolor, retimeSegment, segmentsOf, setSpin, spinOf, zoomSegment } from "./edits";
import { parseCommand } from "./parse";

const OBJECTS = [
  { id: "subject", name: "Au helicoid" },
  { id: "cmp_1", name: "right-handed Au" },
  { id: "cmp_2", name: "left-handed Au" },
];
const ctx = { objects: OBJECTS, segmentCount: 4 };
const one = (text: string) => parseCommand(text, ctx).intents;

describe("말 해석", () => {
  it("색상 변경만 말하면 물체 · 색은 비워 둔다(화면이 묻는다)", () => {
    expect(one("색상 변경")).toEqual([expect.objectContaining({ kind: "color", objectId: null, color: null })]);
  });
  it("색 이름 · 왼손 물체", () => {
    expect(one("왼손 입자를 빨간색으로 바꿔줘")[0]).toMatchObject({ kind: "color", objectId: "cmp_2", color: "#e53935" });
    expect(one("make the right-handed au navy")[0]).toMatchObject({ kind: "color", objectId: "cmp_1", color: "#1a237e" });
    expect(one("색을 #12ab34 로")[0]).toMatchObject({ color: "#12ab34" });
  });
  it("회전: 더 빠르게 · 초당 각도 · 한 바퀴 초 · 멈춤", () => {
    expect(one("회전 더 빠르게")[0]).toMatchObject({ kind: "spin", factor: 1.5 });
    expect(one("천천히 회전")[0].factor).toBeCloseTo(1 / 1.5);
    expect(one("초당 90도로 회전")[0]).toMatchObject({ kind: "spin", degPerSecond: 90 });
    expect(one("한 바퀴 4초로 돌려줘")).toEqual([expect.objectContaining({ kind: "spin", seconds: 4 })]);
    expect(one("회전 멈춰")[0]).toMatchObject({ kind: "spin", stop: true });
  });
  it("줌 · 장면 번호", () => {
    expect(one("2번째 장면 줌 세게")[0]).toMatchObject({ kind: "zoom", segment: 1, factor: 1.5 });
    expect(one("마지막 장면 2배 확대")[0]).toMatchObject({ kind: "zoom", segment: 3, factor: 2 });
    expect(one("zoom out on shot 1")[0].factor).toBeCloseTo(1 / 1.5);
  });
  it("장면 길이: 숫자는 장면 번호와 초를 헷갈리지 않는다", () => {
    expect(one("3번째 장면 6초로")).toEqual([expect.objectContaining({ kind: "time", segment: 2, seconds: 6 })]);
    expect(one("첫 장면 길게")[0]).toMatchObject({ kind: "time", segment: 0, factor: 1.5 });
    expect(one("장면 9 6초")[0].segment).toBeNull(); // 없는 장면은 짐작하지 않음
  });
  it("모르는 말 · 도움", () => {
    expect(one("안녕하세요")).toEqual([]);
    expect(parseCommand("뭘 할 수 있어?", ctx).help).toBe(true);
  });
});

const obj = (id: string): SceneObject =>
  ({ id, name: id, type: "geometry", parent_id: null, visible: true, locked: false, opacity: 1, wireframe: false,
     transform: { position: [0, 0, 0], rotation: [0, 30, 0], scale: [1, 1, 1] },
     material: { base_color: "#cccccc", roughness: 0.3, metalness: 1, measured_metal: "Au" } }) as unknown as SceneObject;

function anim(): Animation {
  return {
    duration: 12, fps: 24, interpolation: "spline",
    camera: [
      { time: 0, position: [0, 0, 10], target: [0, 0, 0], fov: 30 },
      { time: 4, position: [0, 0, 8], target: [0, 0, 0], fov: 30 },
      { time: 8, position: [0, 0, 6], target: [0, 0, 0], fov: 30 },
      { time: 12, position: [0, 0, 6], target: [0, 0, 0], fov: 30 },
    ],
    tracks: [{ object_id: "a", transform: [
      { time: 4, position: [0, 0, 0], rotation: [0, 30, 0], scale: [1, 1, 1], opacity: 0, visible: true },
      { time: 6, position: [0, 0, 0], rotation: [0, 30, 0], scale: [1, 1, 1], opacity: 1, visible: true },
    ], color_range: [] }],
    data_time: { enabled: false, steps_per_second: 1, start_step: 0, loop: false }, particles: [],
    captions: [{ start: 4, end: 8, title: "Second", subtitle: "", place: "lower_left", visible: true }],
    captions_on: true, cuts: [4, 8], shots: [],
  } as unknown as Animation;
}
const scene = { objects: [obj("a")], view: { up_axis: "y" }, camera: null } as unknown as Scene;
const whole = { center: [0, 0, 0] as [number, number, number], radius: 1 };

describe("편집", () => {
  it("장면 나누기: 전환 사이, 제목은 그 시각에 시작하는 자막", () => {
    expect(segmentsOf(anim()).map((s) => [s.start, s.end, s.title])).toEqual([[0, 4, ""], [4, 8, "Second"], [8, 12, ""]]);
  });
  it("색: 측정 금속을 끄거나 둔다", () => {
    expect(recolor(scene, "a", "#ff0000", true).objects[0].material).toMatchObject({ base_color: "#ff0000", measured_metal: null });
    expect(recolor(scene, "a", "#ff0000", false).objects[0].material.measured_metal).toBe("Au");
  });
  it("회전: 키는 그대로 두고 일정 속도를 더한다", () => {
    const next = setSpin(anim(), "a", { axis: 1, deg_per_s: 45, start: 0, end: null });
    expect(next.tracks[0].transform).toHaveLength(2);
    expect(spinOf(next, "a")?.deg_per_s).toBe(45);
    expect(objectAt(next.tracks[0], obj("a"), 6, "spline")).toMatchObject({ opacity: 1, rotation: [0, 30 + 270, 0] });
    expect(spinOf(setSpin(next, "a", null), "a")).toBeNull();
  });
  it("줌: 그 장면의 카메라만 바라보는 점 쪽으로", () => {
    const next = zoomSegment(anim(), scene, 1, 2, whole);
    expect(next.camera.map((k) => k.position[2])).toEqual([10, 4, 6, 6]);
  });
  it("길이: 그 장면은 늘리고 뒤는 민다", () => {
    const next = retimeSegment(anim(), scene, 1, 8, whole);
    expect(next.duration).toBe(16);
    expect(next.cuts).toEqual([4, 12]);
    expect(next.camera.map((k) => k.time)).toEqual([0, 4, 12, 16]);
    expect(next.tracks[0].transform.map((k) => k.time)).toEqual([4, 8]);
    expect(next.captions?.[0]).toMatchObject({ start: 4, end: 12 });
  });
});
