"use client";

import { Line } from "@react-three/drei";
import { useMemo } from "react";
import { MathUtils, Quaternion, Vector3 } from "three";
import { useEditor } from "@/features/editor/state/store";
import { sphereOfBounds } from "@/features/editor/viewport/cameraViews";
import { useViewport } from "@/features/editor/viewport/viewportStore";
import { objectSphere } from "@/features/studios/shots/shotCamera";
import { arcPoint, useSpinPreview } from "./spin";

const AXIS_VEC = [new Vector3(1, 0, 0), new Vector3(0, 1, 0), new Vector3(0, 0, 1)];
const COLOR = "#f2a65a";

/** 돌리기 칸이 열려 있으면, 고른 물체에 회전축(굵은 선 + 끝 화살촉)과 도는 방향(원호 + 화살촉)을 그린다. 렌더에는 나오지 않음. */
export function SpinHelper() {
  const preview = useSpinPreview((s) => s.preview);
  const scene = useEditor((s) => s.scene);
  const bounds = useViewport((s) => s.bounds);
  const obj = preview ? scene.objects.find((o) => o.id === preview.objectId) ?? null : null;
  const shape = useMemo(() => {
    if (!preview || !obj) return null;
    const whole = bounds ? sphereOfBounds(bounds) : { center: [0, 0, 0] as [number, number, number], radius: 10 };
    const r = objectSphere(obj, whole).radius / Math.max(...obj.transform.scale.map(Math.abs), 1e-9);
    const axis = AXIS_VEC[preview.axis];
    const length = r * 1.6;
    const ring = r * 0.9;
    const sign = preview.clockwise ? -1 : 1;
    const arc = Array.from({ length: 49 }, (_, i) => {
      const p = arcPoint(preview.axis, ring, (sign * 1.5 * Math.PI * i) / 48);
      return new Vector3(...p).addScaledVector(axis, length * 0.75);
    });
    const end = arc[arc.length - 1];
    const tangent = end.clone().sub(arc[arc.length - 2]).normalize();
    const tip = new Quaternion().setFromUnitVectors(new Vector3(0, 1, 0), tangent);
    const axisTip = new Quaternion().setFromUnitVectors(new Vector3(0, 1, 0), axis);
    return { axis, length, arc, end, tip, axisTip, cone: r * 0.08 };
  }, [preview, obj, bounds]);
  if (!preview || !obj || !shape) return null;
  const [rx, ry, rz] = obj.transform.rotation.map((d) => MathUtils.degToRad(d));
  const a = shape.axis.clone().multiplyScalar(shape.length);
  return (
    <group position={obj.transform.position} rotation={[rx, ry, rz]} scale={obj.transform.scale} userData={{ helper: true }}>
      <Line points={[a.clone().negate(), a]} color={COLOR} lineWidth={3} dashed dashSize={shape.length * 0.08} gapSize={shape.length * 0.05} />
      <mesh position={a} quaternion={shape.axisTip}>
        <coneGeometry args={[shape.cone, shape.cone * 2.5, 16]} />
        <meshBasicMaterial color={COLOR} />
      </mesh>
      <Line points={shape.arc} color={COLOR} lineWidth={3} />
      <mesh position={shape.end} quaternion={shape.tip}>
        <coneGeometry args={[shape.cone, shape.cone * 2.5, 16]} />
        <meshBasicMaterial color={COLOR} />
      </mesh>
    </group>
  );
}
