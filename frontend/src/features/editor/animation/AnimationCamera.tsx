"use client";

import { useThree } from "@react-three/fiber";
import { useEffect } from "react";
import type { PerspectiveCamera } from "three";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";
import type { CameraState } from "@/lib/api/types";
import { useEditor } from "../state/store";

/** 애니메이션 미리 보기 동안 카메라를 그 시각 값으로(저장하지 않음). 끄면 저장된 카메라로 되돌린다. */
export function AnimationCamera({ camera }: { camera: CameraState | null }) {
  const view = useThree((s) => s.camera) as PerspectiveCamera;
  const controls = useThree((s) => s.controls) as OrbitControlsImpl | null;
  const keyed = useEditor((s) => s.scene.animation.camera.length > 0);

  useEffect(() => {
    if (!keyed || !camera || !controls) return;
    view.position.set(...camera.position);
    view.fov = camera.fov;
    view.updateProjectionMatrix();
    controls.target.set(...camera.target);
    controls.update();
  }, [keyed, camera, controls, view]);

  useEffect(
    () => () => {
      const stored = useEditor.getState().scene.camera;
      if (!stored || !controls) return;
      view.position.set(...stored.position);
      view.fov = stored.fov;
      view.updateProjectionMatrix();
      controls.target.set(...stored.target);
      controls.update();
    },
    [controls, view],
  );
  return null;
}
