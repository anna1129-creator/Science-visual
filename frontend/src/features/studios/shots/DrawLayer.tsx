"use client";

import { Line } from "@react-three/drei";
import { useThree, type ThreeEvent } from "@react-three/fiber";
import { useRef, useState } from "react";
import { DoubleSide, Vector3 } from "three";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";
import { useI18n } from "@/i18n/I18nProvider";
import type { SceneObject } from "@/lib/api/types";
import { geometryObject } from "@/features/editor/state/defaults";
import { addObject } from "@/features/editor/state/sceneOps";
import { useEditor } from "@/features/editor/state/store";
import { useDraw } from "./drawStore";

const round = (v: number) => Math.round(v * 1e6) / 1e6;

/**
 * 직접 그리기(뷰포트 안): 지금 보는 방향에 수직인 판(카메라가 보는 중심을 지남) 위에 마우스로 선을 그리면,
 * 손을 뗄 때 그 선이 관 모양 물체가 된다. 그리는 동안은 화면 돌리기가 꺼진다.
 */
export function DrawLayer() {
  const { t } = useI18n();
  const drawing = useDraw((s) => s.drawing);
  const camera = useThree((s) => s.camera);
  const controls = useThree((s) => s.controls) as OrbitControlsImpl | null;
  const edit = useEditor((s) => s.edit);
  const select = useEditor((s) => s.select);
  const [points, setPoints] = useState<Vector3[]>([]);
  const stroke = useRef<Vector3[]>([]);
  const active = useRef(false);
  if (!drawing) return null;
  const target = controls?.target ?? new Vector3();
  const dist = Math.max(camera.position.distanceTo(target), 1e-6);
  const spacing = dist * 0.008;

  const finish = () => {
    active.current = false;
    const pts = stroke.current;
    stroke.current = [];
    setPoints([]);
    if (pts.length < 2) return;
    const center = pts.reduce((a, p) => a.add(p), new Vector3()).multiplyScalar(1 / pts.length);
    const base = geometryObject("box", t("draw.name"));
    const obj: SceneObject = {
      ...base,
      transform: { ...base.transform, position: [round(center.x), round(center.y), round(center.z)] },
      material: { ...base.material, base_color: "#f2a65a", roughness: 0.4 },
      shape: { ...base.shape!, kind: "tube", tube: { points: pts.slice(0, 1000).map((p) => [round(p.x - center.x), round(p.y - center.y), round(p.z - center.z)]), radius: round(dist * 0.006), smooth: true, closed: false } },
    };
    edit((s) => addObject(s, obj, null));
    select(obj.id);
  };
  const add = (e: ThreeEvent<PointerEvent>) => {
    const last = stroke.current[stroke.current.length - 1];
    if (last && last.distanceTo(e.point) < spacing) return;
    stroke.current = [...stroke.current, e.point.clone()];
    setPoints(stroke.current);
  };

  return (
    <>
      <mesh
        position={target}
        quaternion={camera.quaternion}
        onPointerDown={(e) => {
          e.stopPropagation();
          active.current = true;
          stroke.current = [];
          (e.target as unknown as { setPointerCapture?: (id: number) => void }).setPointerCapture?.(e.pointerId);
          add(e);
        }}
        onPointerMove={(e) => {
          if (!active.current) return;
          e.stopPropagation();
          add(e);
        }}
        onPointerUp={(e) => {
          e.stopPropagation();
          finish();
        }}
        userData={{ helper: true }}
      >
        <planeGeometry args={[dist * 40, dist * 40]} />
        <meshBasicMaterial transparent opacity={0} depthWrite={false} side={DoubleSide} />
      </mesh>
      {points.length > 1 ? <Line points={points} color="#f2a65a" lineWidth={3} userData={{ helper: true }} /> : null}
    </>
  );
}
