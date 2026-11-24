"use client";

import { Html } from "@react-three/drei";
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Color, Matrix4, Quaternion, Vector3, type InstancedMesh, type Plane } from "three";
import { datasets as datasetApi } from "@/lib/api/endpoints";
import type { Dataset, MoleculeDisplay, SceneObject } from "@/lib/api/types";
import { useViewport } from "../viewport/viewportStore";
import { apparentLabel, ballRadius, bondSticks, elementColor } from "./molecule";

const MAX_LABELS = 200;
const BOND_COLOR = "#8a8f98";

interface Props {
  object: SceneObject;
  dataset: Dataset;
  mirrored: boolean;
  planes: Plane[];
  onPick: () => void;
}

/** 분자: 원자는 공(원소 색), 결합은 막대, 입체 중심에는 R/S 글자(거울상으로 보이면 뒤집어 표시). */
export function MoleculeObject({ object, dataset, mirrored, planes, onPick }: Props) {
  const display = dataset.display!;
  const [positions, setPositions] = useState<Float32Array | null>(null);
  const [molecule, setMolecule] = useState<MoleculeDisplay | null>(null);
  const setLoad = useViewport((s) => s.setLoad);
  const geometryLoaded = useViewport((s) => s.geometryLoaded);
  const key = `${dataset.id}:${display.derived_at}`;

  useEffect(() => {
    let live = true;
    setPositions(null);
    setMolecule(null);
    setLoad(object.id, { state: "loading" });
    Promise.all([datasetApi.positions(dataset.id), datasetApi.molecule(dataset.id)]).then(
      ([raw, mol]) => {
        if (!live) return;
        setPositions(new Float32Array(raw.buffer));
        setMolecule(mol);
        setLoad(object.id, { state: "ready" });
        geometryLoaded();
      },
      (error) => live && setLoad(object.id, { state: "failed", error }),
    );
    return () => {
      live = false;
    };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => () => setLoad(object.id, null), [object.id, setLoad]);

  const centers = dataset.meta?.molecule?.stereo.centers ?? [];
  const click = (e: { stopPropagation: () => void }) => {
    e.stopPropagation();
    onPick();
  };
  if (!positions || !molecule) return null;
  const count = molecule.elements.length;
  return (
    <group position={display.origin}>
      <Atoms positions={positions} elements={molecule.elements} object={object} planes={planes} onClick={click} />
      <Bonds positions={positions} molecule={molecule} object={object} planes={planes} onClick={click} />
      {centers.length <= MAX_LABELS
        ? centers
            .filter((c) => c.atom < count)
            .map((c) => (
              <Html key={c.atom} position={[positions[c.atom * 3], positions[c.atom * 3 + 1], positions[c.atom * 3 + 2]]} center zIndexRange={[10, 0]}>
                <span className="pointer-events-none rounded bg-black/70 px-1 text-[11px] font-semibold text-white">{apparentLabel(c.label, mirrored)}</span>
              </Html>
            ))
        : null}
    </group>
  );
}

type Click = { stopPropagation: () => void };

function Atoms({ positions, elements, object, planes, onClick }: { positions: Float32Array; elements: number[]; object: SceneObject; planes: Plane[]; onClick: (e: Click) => void }) {
  const ref = useRef<InstancedMesh>(null);
  const detail = elements.length > 5000 ? [8, 6] : [20, 14];
  useLayoutEffect(() => {
    const mesh = ref.current;
    if (!mesh) return;
    const m = new Matrix4();
    const color = new Color();
    elements.forEach((z, i) => {
      const r = ballRadius(z);
      m.makeScale(r, r, r).setPosition(positions[i * 3], positions[i * 3 + 1], positions[i * 3 + 2]);
      mesh.setMatrixAt(i, m);
      mesh.setColorAt(i, color.set(elementColor(z)));
    });
    mesh.instanceMatrix.needsUpdate = true;
    if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
    mesh.computeBoundingSphere();
  }, [positions, elements]);
  return (
    <instancedMesh key={elements.length} ref={ref} args={[undefined, undefined, elements.length]} onClick={onClick}>
      <sphereGeometry args={[1, detail[0], detail[1]]} />
      <meshStandardMaterial roughness={object.material.roughness} metalness={object.material.metalness} transparent={object.opacity < 1} opacity={object.opacity} clippingPlanes={planes} />
    </instancedMesh>
  );
}

function Bonds({ positions, molecule, object, planes, onClick }: { positions: Float32Array; molecule: MoleculeDisplay; object: SceneObject; planes: Plane[]; onClick: (e: Click) => void }) {
  const ref = useRef<InstancedMesh>(null);
  const sticks = useMemo(() => bondSticks(positions, molecule.bonds, molecule.orders), [positions, molecule]);
  useLayoutEffect(() => {
    const mesh = ref.current;
    if (!mesh) return;
    const m = new Matrix4();
    const q = new Quaternion();
    const up = new Vector3(0, 1, 0);
    const a = new Vector3();
    const b = new Vector3();
    sticks.forEach((s, i) => {
      a.set(...s.start);
      b.set(...s.end);
      const dir = b.clone().sub(a);
      const length = dir.length();
      q.setFromUnitVectors(up, length > 0 ? dir.normalize() : up);
      m.compose(a.clone().add(b).multiplyScalar(0.5), q, new Vector3(s.radius, length, s.radius));
      mesh.setMatrixAt(i, m);
    });
    mesh.instanceMatrix.needsUpdate = true;
    mesh.computeBoundingSphere();
  }, [sticks]);
  if (sticks.length === 0) return null;
  return (
    <instancedMesh key={sticks.length} ref={ref} args={[undefined, undefined, sticks.length]} onClick={onClick}>
      <cylinderGeometry args={[1, 1, 1, 10]} />
      <meshStandardMaterial color={BOND_COLOR} roughness={0.5} transparent={object.opacity < 1} opacity={object.opacity} clippingPlanes={planes} />
    </instancedMesh>
  );
}
