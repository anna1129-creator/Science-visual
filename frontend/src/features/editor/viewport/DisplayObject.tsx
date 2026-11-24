"use client";

import { useThree } from "@react-three/fiber";
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  BackSide,
  Box3,
  Color,
  ConeGeometry,
  Data3DTexture,
  DataTexture,
  DoubleSide,
  FloatType,
  GLSL3,
  InstancedBufferAttribute,
  LinearFilter,
  NearestFilter,
  RedFormat,
  RGBAFormat,
  ShaderMaterial,
  Vector3,
  type InstancedMesh,
  type Plane,
} from "three";
import { LineMaterial, LineSegments2, LineSegmentsGeometry } from "three-stdlib";
import { colorize, sample } from "@/lib/colormaps";
import type { ColorMapName, DerivedManifest, SceneObject, Vec3 } from "@/lib/api/types";
import { buildGeometry } from "./buildGeometry";
import { colorRange, effectiveComponent, type ResolvedVariable } from "./colorRange";
import { loadGeometry, loadValues, loadVolume, type DisplaySource, type RawGeometry } from "./geometryCache";
import { glyphBaseLength, glyphMatrices, segmentArrays, volumeBox } from "./shapes";
import { VOLUME_FRAGMENT, VOLUME_VERTEX } from "./volumeShader";
import { useViewport } from "./viewportStore";

const VOLUME_STEPS = 256;

export interface DisplayProps {
  object: SceneObject;
  source: DisplaySource | null;
  origin: Vec3;
  bounds: number[] | null;
  volume: DerivedManifest["volume"];
  variable: ResolvedVariable | null;
  wireframe: boolean;
  planes: Plane[];
  onPick: () => void;
}

type Click = { stopPropagation: () => void };

/** 표시 데이터 받기 · 색 칠하기 · 종류별로 그리기. 불러오기 상태와 색 범위를 뷰포트에 알린다. */
export function DisplayObject({ object, source, origin, bounds, volume, variable, wireframe, planes, onPick }: DisplayProps) {
  const binding = object.data!;
  const kind = source?.kind ?? null;
  const [raw, setRaw] = useState<RawGeometry | null>(null);
  const [values, setValues] = useState<Float32Array | null>(null);
  const [vectors, setVectors] = useState<Float32Array | null>(null);
  const [grid, setGrid] = useState<Float32Array | null>(null);
  const setLoad = useViewport((s) => s.setLoad);
  const setColor = useViewport((s) => s.setColor);
  const geometryLoaded = useViewport((s) => s.geometryLoaded);
  const component = variable ? effectiveComponent(variable.components, binding) : null;
  const sourceKey = source?.key ?? null;

  useEffect(() => {
    setRaw(null);
    setGrid(null);
    setVectors(null);
    if (!source) return;
    let live = true;
    setLoad(object.id, { state: "loading" });
    const done = () => {
      if (!live) return;
      setLoad(object.id, { state: "ready" });
      geometryLoaded();
    };
    const fail = (error: unknown) => live && setLoad(object.id, { state: "failed", error });
    if (source.kind === "volume") {
      loadVolume(source).then((v) => live && (setGrid(v), done()), fail);
    } else {
      loadGeometry(source).then((g) => live && (setRaw(g), done()), fail);
      if (source.kind === "glyphs") loadValues(source, 0, null).then((v) => live && setVectors(v), fail);
    }
    return () => {
      live = false;
    };
  }, [sourceKey]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    setValues(null);
    if (!source || !variable || source.kind === "volume") return;
    let live = true;
    loadValues(source, variable.displayIndex, component)
      .then((v) => live && setValues(v))
      .catch((error) => live && setLoad(object.id, { state: "failed", error }));
    return () => {
      live = false;
    };
  }, [sourceKey, variable?.displayIndex, component]); // eslint-disable-line react-hooks/exhaustive-deps

  const range = variable ? colorRange(variable, binding) : null;
  const colored = useMemo(
    () => (values && range ? colorize(values, binding.color_map, range[0], range[1]) : null),
    [values, range?.[0], range?.[1], binding.color_map], // eslint-disable-line react-hooks/exhaustive-deps
  );

  useEffect(() => {
    if (range && (colored || (kind === "volume" && grid))) {
      setColor(object.id, { min: range[0], max: range[1], nan: colored?.nan ?? 0, outside: colored?.outside ?? 0 });
    } else setColor(object.id, null);
  }, [colored, grid, kind, range?.[0], range?.[1], object.id, setColor]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(
    () => () => {
      setColor(object.id, null);
      setLoad(object.id, null);
    },
    [object.id, setColor, setLoad],
  );

  const click = (e: Click) => {
    e.stopPropagation();
    onPick();
  };

  if (!source) return null;
  if (kind === "volume") {
    return grid && volume && range ? (
      <VolumeView values={grid} info={volume} range={range} colorMap={binding.color_map} density={object.opacity} onClick={click} />
    ) : null;
  }
  if (!raw) return null;
  return (
    <group position={origin}>
      {kind === "lines" ? (
        <LinesView raw={raw} colors={colored?.colors ?? null} object={object} planes={planes} onClick={click} />
      ) : kind === "glyphs" ? (
        vectors ? (
          <GlyphsView raw={raw} vectors={vectors} colors={colored?.colors ?? null} object={object} bounds={bounds} maxMagnitude={variable?.stats.magnitude?.max ?? null} planes={planes} onClick={click} />
        ) : null
      ) : (
        <SurfaceView raw={raw} kind={kind === "mesh" ? "mesh" : "points"} colors={colored?.colors ?? null} association={variable?.association ?? null} object={object} wireframe={wireframe} planes={planes} onClick={click} />
      )}
    </group>
  );
}

/** 메시 · 점. 셀 값이면 삼각형마다 한 색(보간 없음). */
function SurfaceView({
  raw,
  kind,
  colors,
  association,
  object,
  wireframe,
  planes,
  onClick,
}: {
  raw: RawGeometry;
  kind: "mesh" | "points";
  colors: Float32Array | null;
  association: "point" | "cell" | null;
  object: SceneObject;
  wireframe: boolean;
  planes: Plane[];
  onClick: (e: Click) => void;
}) {
  const geometry = useMemo(() => {
    const expected = association === "cell" ? (raw.triangles?.length ?? 0) / 3 : raw.positions.length / 3;
    const ok = colors && colors.length / 3 === expected;
    return buildGeometry(raw.positions, raw.triangles, ok ? colors : null, ok ? association : null);
  }, [raw, colors, association]);
  useEffect(() => () => geometry.dispose(), [geometry]);
  const useColors = Boolean(geometry.getAttribute("color"));
  const binding = object.data!;
  const common = {
    vertexColors: useColors,
    color: useColors ? "#ffffff" : object.material.base_color,
    transparent: object.opacity < 1,
    opacity: object.opacity,
    clippingPlanes: planes,
  };
  return kind === "mesh" ? (
    <mesh geometry={geometry} onClick={onClick}>
      <meshStandardMaterial
        key={`${useColors}`}
        {...common}
        roughness={object.material.roughness}
        metalness={object.material.metalness}
        wireframe={wireframe || object.wireframe}
        side={DoubleSide}
      />
    </mesh>
  ) : (
    <points geometry={geometry} onClick={onClick}>
      <pointsMaterial key={`${useColors}`} {...common} size={binding.point_size} sizeAttenuation={false} />
    </points>
  );
}

/** 유선 등 선분. 굵기는 화면 픽셀. */
function LinesView({ raw, colors, object, planes, onClick }: { raw: RawGeometry; colors: Float32Array | null; object: SceneObject; planes: Plane[]; onClick: (e: Click) => void }) {
  const size = useThree((s) => s.size);
  const binding = object.data!;
  const line = useMemo(() => {
    const arrays = segmentArrays(raw.positions, raw.segments ?? new Uint32Array(), colors && colors.length === raw.positions.length ? colors : null);
    const geometry = new LineSegmentsGeometry();
    geometry.setPositions(arrays.positions);
    if (arrays.colors) geometry.setColors(arrays.colors);
    const material = new LineMaterial({
      color: arrays.colors ? 0xffffff : new Color(object.material.base_color).getHex(),
      linewidth: binding.line_width,
      vertexColors: Boolean(arrays.colors),
      transparent: object.opacity < 1,
      opacity: object.opacity,
    });
    material.clippingPlanes = planes;
    return new LineSegments2(geometry, material);
  }, [raw, colors, binding.line_width, object.material.base_color, object.opacity, planes]);
  useEffect(() => {
    (line.material as LineMaterial).resolution.set(size.width, size.height);
  }, [line, size.width, size.height]);
  useEffect(
    () => () => {
      line.geometry.dispose();
      (line.material as LineMaterial).dispose();
    },
    [line],
  );
  return <primitive object={line} onClick={onClick} />;
}

/** 벡터 화살표. 길이 ∝ |v|, 방향 = v. */
function GlyphsView({
  raw,
  vectors,
  colors,
  object,
  bounds,
  maxMagnitude,
  planes,
  onClick,
}: {
  raw: RawGeometry;
  vectors: Float32Array;
  colors: Float32Array | null;
  object: SceneObject;
  bounds: number[] | null;
  maxMagnitude: number | null;
  planes: Plane[];
  onClick: (e: Click) => void;
}) {
  const ref = useRef<InstancedMesh>(null);
  const count = raw.positions.length / 3;
  const cone = useMemo(() => {
    const geometry = new ConeGeometry(0.12, 1, 10);
    geometry.translate(0, 0.5, 0);
    return geometry;
  }, []);
  useEffect(() => () => cone.dispose(), [cone]);
  const binding = object.data!;
  useLayoutEffect(() => {
    const mesh = ref.current;
    if (!mesh) return;
    const { matrices } = glyphMatrices(raw.positions, vectors, maxMagnitude ?? 1, glyphBaseLength(bounds, binding.glyph_scale));
    (mesh.instanceMatrix.array as Float32Array).set(matrices);
    mesh.instanceMatrix.needsUpdate = true;
    mesh.instanceColor = colors && colors.length === count * 3 ? new InstancedBufferAttribute(colors, 3) : null;
    mesh.computeBoundingBox();
    mesh.computeBoundingSphere();
  }, [raw, vectors, colors, maxMagnitude, bounds, binding.glyph_scale, count]);
  return (
    <instancedMesh key={count} ref={ref} args={[cone, undefined, count]} onClick={onClick}>
      <meshStandardMaterial
        color={colors ? "#ffffff" : object.material.base_color}
        roughness={object.material.roughness}
        transparent={object.opacity < 1}
        opacity={object.opacity}
        clippingPlanes={planes}
      />
    </instancedMesh>
  );
}

/** 색 지도 256칸 텍스처. */
function lutTexture(name: ColorMapName): DataTexture {
  const data = new Uint8Array(256 * 4);
  for (let i = 0; i < 256; i += 1) {
    const [r, g, b] = sample(name, i / 255);
    data.set([Math.round(r * 255), Math.round(g * 255), Math.round(b * 255), 255], i * 4);
  }
  const texture = new DataTexture(data, 256, 1, RGBAFormat);
  texture.minFilter = texture.magFilter = LinearFilter;
  texture.needsUpdate = true;
  return texture;
}

/** 볼륨 렌더링. 불투명도(opacity)가 밀도 역할. */
function VolumeView({
  values,
  info,
  range,
  colorMap,
  density,
  onClick,
}: {
  values: Float32Array;
  info: NonNullable<DerivedManifest["volume"]>;
  range: [number, number];
  colorMap: ColorMapName;
  density: number;
  onClick: (e: Click) => void;
}) {
  const gl = useThree((s) => s.gl);
  const linear = useMemo(() => Boolean(gl.getContext().getExtension("OES_texture_float_linear")), [gl]);
  const [nx, ny, nz] = info.dimensions;
  const texture = useMemo(() => {
    const tex = new Data3DTexture(values, nx, ny, nz);
    tex.format = RedFormat;
    tex.type = FloatType;
    tex.minFilter = tex.magFilter = linear ? LinearFilter : NearestFilter;
    tex.unpackAlignment = 1;
    tex.needsUpdate = true;
    return tex;
  }, [values, nx, ny, nz, linear]);
  const lut = useMemo(() => lutTexture(colorMap), [colorMap]);
  const material = useMemo(
    () =>
      new ShaderMaterial({
        glslVersion: GLSL3,
        vertexShader: VOLUME_VERTEX,
        fragmentShader: VOLUME_FRAGMENT,
        side: BackSide,
        transparent: true,
        depthWrite: false,
        uniforms: {
          uData: { value: texture },
          uLut: { value: lut },
          uDims: { value: new Vector3(nx, ny, nz) },
          uMin: { value: range[0] },
          uMax: { value: range[1] },
          uDensity: { value: density },
          uSteps: { value: VOLUME_STEPS },
        },
      }),
    [texture, lut, nx, ny, nz], // eslint-disable-line react-hooks/exhaustive-deps
  );
  useEffect(() => {
    material.uniforms.uMin.value = range[0];
    material.uniforms.uMax.value = range[1];
    material.uniforms.uDensity.value = density;
  }, [material, range, density]);
  useEffect(() => () => texture.dispose(), [texture]);
  useEffect(() => () => lut.dispose(), [lut]);
  useEffect(() => () => material.dispose(), [material]);
  const { center, size } = volumeBox(info.dimensions, info.spacing, info.origin);
  return (
    <mesh position={center} scale={size} material={material} onClick={onClick}>
      <boxGeometry args={[1, 1, 1]} />
    </mesh>
  );
}

/** 너무 커서 못 그리는 데이터: 경계 상자만. */
export function BoundsBox({ bounds, onPick }: { bounds: number[]; onPick: () => void }) {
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
