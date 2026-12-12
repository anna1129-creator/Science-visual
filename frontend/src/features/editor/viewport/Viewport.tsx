"use client";

import { GizmoHelper, GizmoViewport, Grid, OrbitControls, TransformControls } from "@react-three/drei";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import { BoxHelper, MathUtils, Plane, Vector3, type Object3D, type PerspectiveCamera } from "three";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";
import type { Dataset, Series, Vec3 } from "@/lib/api/types";
import { findObject, inherited, updateObject } from "../state/sceneOps";
import { useEditor } from "../state/store";
import { sameBounds, visibleBounds } from "./bounds";
import { depthNear, fitDistance, gridCell, sectionPlane, sphereOfBounds, upVector, viewDirection, type ViewPreset } from "./cameraViews";
import { SceneContent } from "./SceneContent";
import { DrawLayer } from "@/features/studios/shots/DrawLayer";
import { SpinHelper } from "@/features/studios/animation/SpinHelper";
import { useDraw } from "@/features/studios/shots/drawStore";
import { AnimationCamera } from "../animation/AnimationCamera";
import { RecordingSampler } from "../animation/recorder";
import { useShownScene } from "../animation/useShownScene";
import { useViewport } from "./viewportStore";

const DEFAULT_CAMERA: Vec3 = [4, 3, 5];
/** 전체 맞춤 뒤 이 시간 안에 범위가 바뀌면(늦게 도착한 모양) 다시 맞춘다. */
const FIT_SETTLE_MS = 2500;

/** 카메라 위쪽 축을 OrbitControls 보다 먼저 정한다(OrbitControls 는 만들 때의 up 을 쓴다). */
function UpAxis({ upAxis }: { upAxis: "y" | "z" }) {
  const camera = useThree((s) => s.camera);
  camera.up.set(...upVector(upAxis));
  return null;
}

/** 보이는 범위를 0.5초마다 계산해 둔다(전체 맞춤 · 단면 · 그리드에 씀). */
function BoundsTracker() {
  const scene = useThree((s) => s.scene);
  const setBounds = useViewport((s) => s.setBounds);
  const last = useRef(0);
  useFrame(({ clock }) => {
    if (clock.elapsedTime - last.current < 0.5) return;
    last.current = clock.elapsedTime;
    const root = scene.getObjectByName("scene-root");
    const next = root ? visibleBounds(root) : null;
    if (!sameBounds(next, useViewport.getState().bounds)) setBounds(next);
  });
  return null;
}

/** 전체 맞춤 · 보기 방향 · 저장된 카메라. */
function CameraController() {
  const camera = useThree((s) => s.camera) as PerspectiveCamera;
  const controls = useThree((s) => s.controls) as OrbitControlsImpl | null;
  const command = useEditor((s) => s.command);
  const projectId = useEditor((s) => s.projectId);
  const upAxis = useEditor((s) => s.scene.view.up_axis);
  const bounds = useViewport((s) => s.bounds);
  const pendingFit = useRef(false);
  const fitUntil = useRef(0);

  // 깊이 범위는 늘 보는 거리에 맞춘다(저장된 카메라 · 확대 · 타임라인 포함). 안 맞으면 얇은 층들이 얼룩덜룩하게 섞여 보인다.
  useFrame(() => {
    if (!controls) return;
    const near = depthNear(camera.position.distanceTo(controls.target), camera.near);
    if (near === camera.near) return;
    camera.near = near;
    camera.far = near * 1e6;
    camera.updateProjectionMatrix();
  });

  const saveCamera = () => {
    if (!controls) return;
    const position = camera.position.toArray() as Vec3;
    const target = controls.target.toArray() as Vec3;
    useEditor.getState().edit((scene) => ({ ...scene, camera: { position, target, fov: camera.fov } }));
  };

  const place = (dir: Vec3, center: Vec3, distance: number) => {
    if (!controls) return;
    camera.position.set(center[0] + dir[0] * distance, center[1] + dir[1] * distance, center[2] + dir[2] * distance);
    controls.target.set(...center);
    controls.update();
    saveCamera();
  };

  const fit = (): boolean => {
    const current = useViewport.getState().bounds;
    if (!current || !controls) return false;
    const { center, radius } = sphereOfBounds(current);
    const dir = camera.position.clone().sub(controls.target);
    const unit: Vec3 = dir.lengthSq() > 0 ? (dir.normalize().toArray() as Vec3) : viewDirection("perspective", upAxis);
    place(unit, center, fitDistance(radius, camera.fov));
    return true;
  };

  const preset = (name: ViewPreset) => {
    if (!controls) return;
    const current = useViewport.getState().bounds;
    const { center, radius } = current ? sphereOfBounds(current) : { center: controls.target.toArray() as Vec3, radius: 0 };
    const distance = current ? fitDistance(radius, camera.fov) : camera.position.distanceTo(controls.target);
    place(viewDirection(name, upAxis), center, distance);
  };

  useEffect(() => {
    const stored = useEditor.getState().scene.camera;
    if (!controls) return;
    if (stored) {
      camera.position.set(...stored.position);
      camera.fov = stored.fov;
      camera.updateProjectionMatrix();
      controls.target.set(...stored.target);
      controls.update();
    } else {
      camera.position.set(...DEFAULT_CAMERA);
      controls.target.set(0, 0, 0);
      controls.update();
    }
  }, [projectId, controls]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!command || !controls) return;
    if (command.kind === "fit") {
      pendingFit.current = !fit();
      fitUntil.current = performance.now() + FIT_SETTLE_MS;
    } else preset(command.preset as ViewPreset);
  }, [command?.nonce, controls]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!bounds) return;
    if (pendingFit.current || performance.now() < fitUntil.current) pendingFit.current = !fit();
  }, [bounds]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!controls) return;
    const onEnd = () => saveCamera();
    controls.addEventListener("end", onEnd);
    return () => controls.removeEventListener("end", onEnd);
  }, [controls]); // eslint-disable-line react-hooks/exhaustive-deps

  return null;
}

/** 고른 물체 테두리. */
function SelectionBox({ target }: { target: Object3D }) {
  const helper = useMemo(() => new BoxHelper(target, "#4c9aff"), [target]);
  useFrame(() => helper.update());
  useEffect(() => () => helper.dispose(), [helper]);
  return <primitive object={helper} userData={{ helper: true }} />;
}

/** 이동 · 회전 · 크기 손잡이. 놓을 때 장면에 기록한다. */
function Gizmo() {
  const selectedId = useEditor((s) => s.selectedId);
  const mode = useEditor((s) => s.gizmo);
  const scene = useEditor((s) => s.scene);
  const target = useViewport((s) => (selectedId ? s.objects[selectedId] : undefined));
  const selected = findObject(scene, selectedId);
  if (!selected || !target) return null;
  const blocked = inherited(scene, selected.id, "locked") || inherited(scene, selected.id, "hidden");
  const commit = () => {
    const scale = target.scale.toArray() as Vec3;
    if (scale.some((s) => Math.abs(s) < 1e-9)) return;
    const rotation = [target.rotation.x, target.rotation.y, target.rotation.z].map((r) => MathUtils.radToDeg(r)) as Vec3;
    useEditor.getState().edit((s) =>
      updateObject(s, selected.id, { transform: { position: target.position.toArray() as Vec3, rotation, scale } }),
    );
  };
  return (
    <>
      <SelectionBox target={target} />
      {blocked ? null : <TransformControls object={target} mode={mode} onMouseUp={commit} />}
    </>
  );
}

/** 스크린샷 함수 등록(preserveDrawingBuffer 가 켜져 있어야 함). */
function CaptureRegistrar() {
  const gl = useThree((s) => s.gl);
  const setCapture = useViewport((s) => s.setCapture);
  useEffect(() => {
    setCapture(() => gl.domElement.toDataURL("image/png"));
    return () => setCapture(null);
  }, [gl, setCapture]);
  return null;
}

/** 3D 뷰포트. */
export function Viewport({ datasets, series }: { datasets: Dataset[]; series: Series[] }) {
  const preview = useEditor((s) => s.preview);
  const { scene, animated } = useShownScene(datasets, series);
  const select = useEditor((s) => s.select);
  const bounds = useViewport((s) => s.bounds);
  const drawing = useDraw((s) => s.drawing);
  const { view, section } = scene;
  const radius = bounds ? sphereOfBounds(bounds).radius : null;
  const cell = gridCell(radius);
  const planes = useMemo(() => {
    if (!section.enabled) return [];
    const { normal, constant } = sectionPlane(section.axis, section.position, section.flip);
    return [new Plane(new Vector3(...normal), constant)];
  }, [section.enabled, section.axis, section.position, section.flip]);

  return (
    <Canvas
      className="h-full w-full"
      gl={{ preserveDrawingBuffer: true, antialias: true }}
      camera={{ position: DEFAULT_CAMERA, fov: 50, near: 0.01, far: 10000 }}
      onCreated={({ gl }) => {
        gl.localClippingEnabled = true;
      }}
      onPointerMissed={(e) => {
        if (e.button === 0) select(null);
      }}
    >
      <color attach="background" args={[view.background]} />
      <UpAxis upAxis={view.up_axis} />
      <SceneContent scene={scene} datasets={datasets} series={series} planes={planes} />
      {view.grid ? (
        <Grid
          infiniteGrid
          cellSize={cell}
          sectionSize={cell * 10}
          fadeDistance={(radius ?? 10) * 20}
          cellColor="#3a4452"
          sectionColor="#56657a"
          rotation={view.up_axis === "z" ? [MathUtils.degToRad(90), 0, 0] : [0, 0, 0]}
          userData={{ helper: true }}
        />
      ) : null}
      {view.axes ? <axesHelper args={[cell * 5]} userData={{ helper: true }} /> : null}
      <OrbitControls key={view.up_axis} makeDefault enableDamping={false} enabled={!drawing} />
      <DrawLayer />
      {preview || animated ? null : <SpinHelper />}
      <CameraController />
      <BoundsTracker />
      {preview || animated ? null : <Gizmo />}
      {animated ? <AnimationCamera camera={scene.camera} /> : null}
      <CaptureRegistrar />
      {preview || animated ? null : <RecordingSampler />}
      {view.axes ? (
        <GizmoHelper alignment="bottom-right" margin={[64, 64]}>
          <GizmoViewport axisColors={["#e5534b", "#57ab5a", "#539bf5"]} labelColor="#0b0e13" />
        </GizmoHelper>
      ) : null}
    </Canvas>
  );
}
