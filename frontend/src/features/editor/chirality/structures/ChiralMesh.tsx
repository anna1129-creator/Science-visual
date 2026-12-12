"use client";

import { useThree } from "@react-three/fiber";
import { useEffect, useMemo } from "react";
import type { Plane } from "three";
import { BufferAttribute, BufferGeometry, DoubleSide } from "three";
import type { SceneObject } from "@/lib/api/types";
import { useGrowClip } from "../../animation/growClip";
import { useViewport } from "../../viewport/viewportStore";
import { decodeFloat32, decodeUint32, useChiralBuild } from "./build";
import { metalEnvironment } from "./metalEnvironment";

/** 부품 마감 → [거칠기, 금속성]. 렌더(app/render/package.py PART_FINISH)와 같은 값. */
const FINISH = { metal: [0.28, 1], glass: [0.12, 0], glossy: [0.22, 0], matte: [0.7, 0] } as const;

/** 카이랄 구조 모양(서버가 만든 메시 그대로). 주 부분은 물체 재질, 나머지(지지대 · 기판 등)는 역할 색 · 불투명도. */
export function ChiralMesh({ object, planes, wireframe, onPick }: { object: SceneObject; planes: Plane[]; wireframe: boolean; onPick: () => void }) {
  const { build } = useChiralBuild(object.shape?.chiral);
  const geometryLoaded = useViewport((s) => s.geometryLoaded);
  const gl = useThree((s) => s.gl);
  const environment = useMemo(() => metalEnvironment(gl), [gl]);
  const parts = useMemo(
    () =>
      (build?.parts ?? []).map((part) => {
        const geometry = new BufferGeometry();
        geometry.setAttribute("position", new BufferAttribute(decodeFloat32(part.positions), 3));
        geometry.setIndex(new BufferAttribute(decodeUint32(part.indices), 1));
        geometry.computeVertexNormals();
        geometry.computeBoundingSphere();
        return { part, geometry };
      }),
    [build],
  );
  useEffect(() => {
    if (parts.length) geometryLoaded();
    return () => parts.forEach((p) => p.geometry.dispose());
  }, [parts, geometryLoaded]);

  const click = (e: { stopPropagation: () => void }) => {
    e.stopPropagation();
    onPick();
  };
  const m = object.material;
  const { key: clipKey, ...clip } = useGrowClip(object.preview_grow);
  if (object.preview_grow !== undefined && object.preview_grow !== null && object.preview_grow <= 0) return null;
  return (
    <>
      {parts.map(({ part, geometry }, i) => {
        const main = part.color === null;
        const [roughness, metalness] = main ? [m.roughness, m.metalness] : part.finish ? FINISH[part.finish] : [0.5, 0];
        const opacity = object.opacity * part.opacity;
        return (
          <mesh key={`${part.role}-${i}`} geometry={geometry} onClick={click} renderOrder={main || opacity >= 1 ? 0 : 1}>
            <meshStandardMaterial
              key={clipKey}
              {...clip}
              color={main ? m.base_color : part.color!}
              roughness={roughness}
              metalness={metalness}
              envMap={metalness > 0 ? environment : null}
              transparent={opacity < 1}
              opacity={opacity}
              depthWrite={opacity >= 1}
              wireframe={wireframe || object.wireframe}
              side={DoubleSide}
              clippingPlanes={planes}
            />
          </mesh>
        );
      })}
    </>
  );
}
