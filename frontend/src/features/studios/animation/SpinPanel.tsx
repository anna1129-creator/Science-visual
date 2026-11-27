"use client";

import { useEffect, useState } from "react";
import { Button, Notice } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { Animation, SceneObject } from "@/lib/api/types";
import { useEditor } from "@/features/editor/state/store";
import { sphereOfBounds } from "@/features/editor/viewport/cameraViews";
import { useViewport } from "@/features/editor/viewport/viewportStore";
import { applyShots, type ShotPlan } from "@/features/studios/shots/shotCamera";
import { spinAnimation, useSpinPreview, type SpinAxis } from "./spin";

const AXES: { axis: SpinAxis; key: string }[] = [{ axis: 1, key: "spin.axisModel" }, { axis: 0, key: "spin.axisSide" }, { axis: 2, key: "spin.axisFront" }];

/**
 * 돌리기: 축 · 방향 · 한 바퀴 시간 · 바퀴 수를 단추로 고르고 [돌리기 넣기] 하면 회전 키 두 개와 영상 길이가 저절로 맞춰진다.
 * 칸이 보이는 동안 가운데 화면에 회전축과 도는 방향이 화살표로 보인다.
 */
export function SpinPanel({ object }: { object: SceneObject }) {
  const { t } = useI18n();
  const edit = useEditor((s) => s.edit);
  const setTimeline = useEditor((s) => s.setTimeline);
  const bounds = useViewport((s) => s.bounds);
  const setPreview = useSpinPreview((s) => s.setPreview);
  const [axis, setAxis] = useState<SpinAxis>(1);
  const [clockwise, setClockwise] = useState(false);
  const [seconds, setSeconds] = useState(8);
  const [turns, setTurns] = useState(1);
  const [done, setDone] = useState<string | null>(null);

  useEffect(() => {
    setPreview({ objectId: object.id, axis, clockwise });
    return () => setPreview(null);
  }, [object.id, axis, clockwise, setPreview]);

  const apply = () => {
    edit((s) => {
      let anim = spinAnimation(s.animation as Animation, object, { axis, clockwise, secondsPerTurn: seconds, turns });
      const shots = (anim.shots ?? []) as ShotPlan[];
      if (shots.length) {
        // 장면이 있으면 마지막 장면 길이를 늘려 영상 길이를 회전 시간에 맞춘다(장면이 더 길면 그대로)
        const sum = shots.reduce((a, x) => a + x.duration, 0);
        const total = seconds * turns;
        const next = sum < total ? shots.map((x, i) => (i === shots.length - 1 ? { ...x, duration: Math.round((x.duration + total - sum) * 1000) / 1000 } : x)) : shots;
        const whole = bounds ? sphereOfBounds(bounds) : { center: [0, 0, 0] as [number, number, number], radius: 10 };
        anim = { ...applyShots(anim, next, s, whole), tracks: anim.tracks, interpolation: "linear" };
      }
      return { ...s, animation: anim };
    });
    setTimeline({ time: 0, preview: true, playing: true });
    setDone(t("spin.done", { seconds: seconds * turns }));
  };

  const choice = (on: boolean, label: string, go: () => void) => (
    <Button variant={on ? "primary" : "default"} onClick={go}>{label}</Button>
  );

  return (
    <div className="flex flex-col gap-1.5 px-2 text-[12px]">
      <p className="text-[11px] text-muted">{t("spin.about")}</p>
      <div className="text-[11px] font-semibold">{t("spin.axis")}</div>
      <div className="flex flex-wrap gap-1">{AXES.map((a) => choice(axis === a.axis, t(a.key as never), () => setAxis(a.axis)))}</div>
      <div className="text-[11px] font-semibold">{t("spin.direction")}</div>
      <div className="flex flex-wrap gap-1">
        {choice(!clockwise, `↺ ${t("spin.ccw")}`, () => setClockwise(false))}
        {choice(clockwise, `↻ ${t("spin.cw")}`, () => setClockwise(true))}
      </div>
      <p className="text-[11px] text-muted">{t("spin.lookHint")}</p>
      <div className="text-[11px] font-semibold">{t("spin.speed")}</div>
      <div className="flex flex-wrap gap-1">
        {[4, 8, 12, 20].map((v) => choice(seconds === v, t("spin.secondsPerTurn", { s: v }), () => setSeconds(v)))}
      </div>
      <div className="text-[11px] font-semibold">{t("spin.turns")}</div>
      <div className="flex flex-wrap gap-1">{[1, 2, 3].map((v) => choice(turns === v, t("spin.turnsN", { n: v }), () => setTurns(v)))}</div>
      <Button variant="primary" onClick={apply}>{t("spin.apply", { seconds: seconds * turns })}</Button>
      {done ? <Notice tone="info">{done}</Notice> : null}
    </div>
  );
}
