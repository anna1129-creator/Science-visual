"use client";

import { useEffect, useMemo, useRef } from "react";
import type { Group, Plane } from "three";
import { CatmullRomCurve3, Curve, CurvePath, DoubleSide, LineCurve3, MathUtils, TubeGeometry, Vector3 } from "three";
import type { Dataset, Helix, Scene, SceneObject, Series } from "@/lib/api/types";
import { helixPoint, mirrorSign } from "../chirality/chirality";
import { ChiralMesh } from "../chirality/structures/ChiralMesh";
import { inherited } from "../state/sceneOps";
import { useEditor } from "../state/store";
import { childrenOf } from "../state/tree";
import { AnalysisObject } from "./AnalysisObject";
import { DatasetObject } from "./DatasetObject";
import { useViewport } from "./viewportStore";

interface NodeProps {
  object: SceneObject;
  scene: Scene;
  datasets: Map<number, Dataset>;
  series: Map<number, Series>;
  planes: Plane[];
  wireframe: boolean;
  selectedId: string | null;
}

/** 장면 물체 하나와 그 아이들. 그룹의 변환은 아이에게 이어진다. */
function SceneNode({ object, scene, datasets, series, planes, wireframe, selectedId }: NodeProps) {
  const ref = useRef<Group>(null);
  const register = useViewport((s) => s.register);
  const select = useEditor((s) => s.select);
  const locked = inherited(scene, object.id, "locked");
  const pick = () => {
    if (!locked) select(object.id);
  };

  useEffect(() => {
    register(object.id, ref.current);
    return () => register(object.id, null);
  }, [object.id, register]);

  const [rx, ry, rz] = object.transform.rotation.map((d) => MathUtils.degToRad(d));
  return (
    <group ref={ref} name={object.id} visible={object.visible} position={object.transform.position} rotation={[rx, ry, rz]} scale={object.transform.scale}>
      {object.type === "geometry" ? <ShapeMesh object={object} planes={planes} wireframe={wireframe} onPick={pick} /> : null}
      {object.type === "dataset" ? (
        <DatasetObject
          object={object}
          dataset={datasets.get(object.data!.dataset_id)}
          series={object.data!.series_id ? series.get(object.data!.series_id) : undefined}
          wireframe={wireframe}
          planes={planes}
          mirrored={mirrorSign(scene, object.id) < 0}
          onPick={pick}
        />
      ) : null}
      {object.type === "analysis" ? (
        <AnalysisObject object={object} dataset={datasets.get(object.data!.dataset_id)} wireframe={wireframe} planes={planes} onPick={pick} />
      ) : null}
      {object.type === "light" ? <LightNode object={object} selected={selectedId === object.id} onPick={pick} /> : null}
      {childrenOf(scene, object.id).map((child) => (
        <SceneNode key={child.id} object={child} scene={scene} datasets={datasets} series={series} planes={planes} wireframe={wireframe} selectedId={selectedId} />
      ))}
    </group>
  );
}

/** 나선 곡선(0 ~ 1 → helixPoint). */
class HelixCurve extends Curve<Vector3> {
  constructor(private readonly helix: Helix) {
    super();
  }

  getPoint(u: number, target = new Vector3()): Vector3 {
    const [x, y, z] = helixPoint(this.helix, u * 2 * Math.PI * this.helix.turns);
    return target.set(x, y, z);
  }
}

/** 나선 관 모양. 한 바퀴에 64 마디. */
function useHelixGeometry(helix: Helix | null | undefined): TubeGeometry | null {
  const { handedness, turns, radius, pitch, tube_radius: tube } = helix ?? {};
  const geometry = useMemo(() => {
    if (!handedness || !turns || !radius || !pitch || !tube) return null;
    const segments = Math.min(4000, Math.max(32, Math.ceil(turns * 64)));
    return new TubeGeometry(new HelixCurve({ handedness, turns, radius, pitch, tube_radius: tube }), segments, tube, 12, false);
  }, [handedness, turns, radius, pitch, tube]);
  useEffect(() => () => geometry?.dispose(), [geometry]);
  return geometry;
}

/** 그린 선 → 관. 부드럽게면 Catmull-Rom(렌더의 geometry.catmull_rom 과 같은 곡선), 아니면 꺾인 선 그대로. */
function useTubeGeometry(tube: NonNullable<SceneObject["shape"]>["tube"]): TubeGeometry | null {
  const key = tube ? JSON.stringify(tube) : "";
  const geometry = useMemo(() => {
    if (!tube || tube.points.length < 2) return null;
    const pts = tube.points.map((p) => new Vector3(...p));
    let curve: Curve<Vector3>;
    if (tube.smooth) curve = new CatmullRomCurve3(pts, tube.closed, "catmullrom", 0.5);
    else {
      const path = new CurvePath<Vector3>();
      const all = tube.closed ? [...pts, pts[0]] : pts;
      for (let i = 0; i < all.length - 1; i++) path.add(new LineCurve3(all[i], all[i + 1]));
      curve = path;
    }
    return new TubeGeometry(curve, Math.min(4000, Math.max(16, tube.points.length * 8)), tube.radius, 12, tube.closed && tube.smooth);
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => geometry?.dispose(), [geometry]);
  return geometry;
}

/** 참고용 기본 도형. 크기는 안쪽 스케일로. 나선은 helix 설정 그대로(크기 칸은 쓰지 않음). */
function ShapeMesh({ object, planes, wireframe, onPick }: { object: SceneObject; planes: Plane[]; wireframe: boolean; onPick: () => void }) {
  const shape = object.shape!;
  const helix = useHelixGeometry(shape.kind === "helix" ? shape.helix : null);
  const tube = useTubeGeometry(shape.kind === "tube" ? shape.tube : null);
  const scale: [number, number, number] = shape.kind === "plane" ? [shape.size[0], shape.size[1], 1] : shape.size;
  const click = (e: { stopPropagation: () => void }) => {
    e.stopPropagation();
    onPick();
  };
  const material = (
    <meshStandardMaterial
      color={object.material.base_color}
      roughness={object.material.roughness}
      metalness={object.material.metalness}
      transparent={object.opacity < 1}
      opacity={object.opacity}
      wireframe={wireframe || object.wireframe}
      side={DoubleSide}
      clippingPlanes={planes}
    />
  );
  if (shape.kind === "chiral") return <ChiralMesh object={object} planes={planes} wireframe={wireframe} onPick={onPick} />;
  if (shape.kind === "tube") {
    return tube ? (
      <mesh key="tube" geometry={tube} onClick={click}>
        {material}
      </mesh>
    ) : null;
  }
  if (shape.kind === "helix") {
    return helix ? (
      <mesh key="helix" geometry={helix} onClick={click}>
        {material}
      </mesh>
    ) : null;
  }
  return (
    <mesh key="basic" scale={scale} onClick={click}>
      {shape.kind === "box" ? <boxGeometry args={[1, 1, 1]} /> : null}
      {shape.kind === "sphere" ? <sphereGeometry args={[0.5, 48, 24]} /> : null}
      {shape.kind === "plane" ? <planeGeometry args={[1, 1]} /> : null}
      {material}
    </mesh>
  );
}

/** 조명. 표시 구슬은 고른 때만 보여 스크린샷에 남지 않는다. */
function LightNode({ object, selected, onPick }: { object: SceneObject; selected: boolean; onPick: () => void }) {
  const light = object.light!;
  return (
    <>
      {light.kind === "ambient" ? (
        <ambientLight intensity={light.intensity} color={light.color} />
      ) : (
        <directionalLight intensity={light.intensity} color={light.color} />
      )}
      {selected ? (
        <mesh
          userData={{ helper: true }}
          onClick={(e) => {
            e.stopPropagation();
            onPick();
          }}
        >
          <octahedronGeometry args={[0.15]} />
          <meshBasicMaterial color={light.color} wireframe />
        </mesh>
      ) : null}
    </>
  );
}

/** 장면 뿌리. 조명이 하나도 없으면 기본 조명을 켠다. */
export function SceneContent({ scene, datasets, series, planes }: { scene: Scene; datasets: Dataset[]; series: Series[]; planes: Plane[] }) {
  const wireframe = useEditor((s) => s.wireframeAll);
  const selectedId = useEditor((s) => s.selectedId);
  const byId = useMemo(() => new Map(datasets.map((d) => [d.id, d])), [datasets]);
  const seriesById = useMemo(() => new Map(series.map((s) => [s.id, s])), [series]);
  const hasLights = scene.objects.some((o) => o.type === "light" && !inherited(scene, o.id, "hidden"));
  return (
    <group name="scene-root">
      {hasLights ? null : (
        <>
          <hemisphereLight args={["#ffffff", "#30343a", 0.9]} />
          <directionalLight position={[5, 10, 7]} intensity={1.4} />
        </>
      )}
      {childrenOf(scene, null).map((object) => (
        <SceneNode key={object.id} object={object} scene={scene} datasets={byId} series={seriesById} planes={planes} wireframe={wireframe} selectedId={selectedId} />
      ))}
    </group>
  );
}
