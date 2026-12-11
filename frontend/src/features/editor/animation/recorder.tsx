"use client";

import { useFrame } from "@react-three/fiber";
import { useRef } from "react";
import { MathUtils, type PerspectiveCamera } from "three";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";
import { create } from "zustand";
import type { Vec3 } from "@/lib/api/types";
import { useViewport } from "../viewport/viewportStore";
import { MAX_SECONDS, SAMPLE_HZ, type Sample } from "./recording";

/** 녹화 상태(저장하지 않음). 기록은 화면을 다시 그리지 않게 store 밖 배열에 모은다. */
let samples: Sample[] = [];
export const useRecorder = create<{ recording: boolean; t0: number; startedAt: number; start: (t0: number) => void; stop: () => void; take: () => Sample[] }>((set) => ({
  recording: false,
  t0: 0,
  startedAt: 0,
  start: (t0) => {
    samples = [];
    set({ recording: true, t0, startedAt: performance.now() });
  },
  stop: () => set({ recording: false }),
  /** 모은 기록을 꺼내고 비운다. */
  take: () => {
    const out = samples;
    samples = [];
    return out;
  },
}));

const v3 = (v: { x: number; y: number; z: number }): Vec3 => [v.x, v.y, v.z];

/** 캔버스 안: 녹화 중이면 초당 SAMPLE_HZ 번 카메라 · 물체(손잡이로 옮기는 중인 값 포함)를 기록. MAX_SECONDS 가 지나면 멈춤. */
export function RecordingSampler() {
  const last = useRef(0);
  useFrame((state) => {
    const { recording, startedAt, stop } = useRecorder.getState();
    if (!recording) return;
    const now = performance.now();
    if (now - last.current < 1000 / SAMPLE_HZ && samples.length) return;
    last.current = now;
    const t = (now - startedAt) / 1000;
    if (t > MAX_SECONDS) {
      stop();
      return;
    }
    const camera = state.camera as PerspectiveCamera;
    const controls = state.controls as unknown as OrbitControlsImpl | null;
    const objects: Sample["objects"] = {};
    for (const [id, o] of Object.entries(useViewport.getState().objects)) {
      if (!o) continue;
      objects[id] = {
        position: v3(o.position),
        rotation: [MathUtils.radToDeg(o.rotation.x), MathUtils.radToDeg(o.rotation.y), MathUtils.radToDeg(o.rotation.z)],
        scale: v3(o.scale),
      };
    }
    samples.push({ t, camera: { position: v3(camera.position), target: controls ? v3(controls.target) : [0, 0, 0], fov: camera.fov }, objects });
  });
  return null;
}
