"use client";

import { useEffect, useMemo, useState } from "react";
import { Box3, DoubleSide, Vector3, type Plane } from "three";
import { colorize } from "@/lib/colormaps";
import type { Dataset, SceneObject } from "@/lib/api/types";
import { buildGeometry } from "./buildGeometry";
import { boundVariable, colorRange, effectiveComponent } from "./colorRange";
import { loadGeometry, loadValues, type RawGeometry } from "./geometryCache";
import { useViewport } from "./viewportStore";

interface Props {
  object: SceneObject;
  dataset: Dataset | undefined;
  wireframe: boolean;
  planes: Plane[];
  onPick: () => void;
}

/** 데이터셋 물체. 표시 파일을 받아 메시 · 점 · 경계 상자로 그린다. */
export function DatasetObject({ object, dataset, wireframe, planes, onPick }: Props) {
  const binding = object.data!;
  const display = dataset?.display ?? null;
  const [raw, setRaw] = useState<RawGeometry | null>(null);
  const [values, setValues] = useState<Float32Array | null>(null);
  const setLoad = useViewport((s) => s.setLoad);
  const setColor = useViewport((s) => s.setColor);
  const geometryLoaded = useViewport((s) => s.geometryLoaded);

  const drawable = dataset?.status === "ready" && (display?.kind === "mesh" || display?.kind === "points");
  const chosen = boundVariable(dataset, binding);
  const component = chosen ? effectiveComponent(chosen.meta, binding) : null;

  useEffect(() => {
    if (!dataset || !drawable) {
      setRaw(null);
      return;
    }
    let live = true;
    setLoad(object.id, { state: "loading" });
    loadGeometry(dataset)
      .then((g) => {
        if (!live) return;
        setRaw(g);
        setLoad(object.id, { state: "ready" });
        geometryLoaded();
      })
      .catch((error) => live && setLoad(object.id, { state: "failed", error }));
    return () => {
      live = false;
    };
  }, [dataset, drawable, object.id, setLoad, geometryLoaded]);

  useEffect(() => {
    if (!dataset || !drawable || !chosen) {
      setValues(null);
      return;
    }
    let live = true;
    loadValues(dataset, chosen.display.index, component)
      .then((v) => live && setValues(v))
      .catch((error) => live && setLoad(object.id, { state: "failed", error }));
    return () => {
      live = false;
    };
  }, [dataset, drawable, chosen?.display.index, component, object.id, setLoad]); // eslint-disable-line react-hooks/exhaustive-deps

  const range = chosen ? colorRange(chosen.meta, binding) : null;
  const colored = useMemo(() => {
    if (!values || !range) return null;
    return colorize(values, binding.color_map, range[0], range[1]);
  }, [values, range?.[0], range?.[1], binding.color_map]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (colored && range) setColor(object.id, { min: range[0], max: range[1], nan: colored.nan, outside: colored.outside });
    else setColor(object.id, null);
  }, [colored, range?.[0], range?.[1], object.id, setColor]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => () => {
    setColor(object.id, null);
    setLoad(object.id, null);
  }, [object.id, setColor, setLoad]);

  const geometry = useMemo(() => {
    if (!raw) return null;
    const association = chosen?.display.association ?? null;
    const sizeOk = colored && colored.colors.length / 3 === (association === "cell" ? (raw.triangles?.length ?? 0) / 3 : raw.positions.length / 3);
    return buildGeometry(raw.positions, raw.triangles, sizeOk ? colored.colors : null, sizeOk ? association : null);
  }, [raw, colored, chosen?.display.association]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => () => geometry?.dispose(), [geometry]);

  const transparent = object.opacity < 1;
  const useColors = Boolean(geometry?.getAttribute("color"));
  const click = (e: { stopPropagation: () => void }) => {
    e.stopPropagation();
    onPick();
  };

  if (display?.kind === "bbox" && display.bounds) {
    return <BoundsBox bounds={display.bounds} onPick={onPick} />;
  }
  if (!geometry || !display) return null;

  return (
    <group position={display.origin}>
      {display.kind === "mesh" ? (
        <mesh geometry={geometry} onClick={click}>
          <meshStandardMaterial
            key={`${useColors}`}
            vertexColors={useColors}
            color={useColors ? "#ffffff" : object.material.base_color}
            roughness={object.material.roughness}
            metalness={object.material.metalness}
            transparent={transparent}
            opacity={object.opacity}
            wireframe={wireframe || object.wireframe}
            side={DoubleSide}
            clippingPlanes={planes}
          />
        </mesh>
      ) : (
        <points geometry={geometry} onClick={click}>
          <pointsMaterial
            key={`${useColors}`}
            vertexColors={useColors}
            color={useColors ? "#ffffff" : object.material.base_color}
            size={binding.point_size}
            sizeAttenuation={false}
            transparent={transparent}
            opacity={object.opacity}
            clippingPlanes={planes}
          />
        </points>
      )}
    </group>
  );
}

/** 너무 커서 못 그리는 데이터: 경계 상자만. */
function BoundsBox({ bounds, onPick }: { bounds: number[]; onPick: () => void }) {
  const box = useMemo(() => new Box3(new Vector3(bounds[0], bounds[2], bounds[4]), new Vector3(bounds[1], bounds[3], bounds[5])), [bounds]);
  return (
    <box3Helper
      args={[box]}
      onClick={(e) => {
        e.stopPropagation();
        onPick();
      }}
    />
  );
}
