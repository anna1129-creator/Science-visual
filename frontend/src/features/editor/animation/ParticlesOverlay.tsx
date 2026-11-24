"use client";

import { useEffect, useMemo, useState } from "react";
import { BufferAttribute, BufferGeometry } from "three";
import type { Derivation, ParticleSetting } from "@/lib/api/types";
import { loadGeometry, loadValues, type DisplaySource, type RawGeometry } from "../viewport/geometryCache";
import { positionsAt } from "./particles";

const PIXELS = 6;

/** 유선 위 입자(미리 보기). 적분 시간 τ 를 따라 움직인다. τ 가 없으면 그리지 않는다. */
export function ParticlesOverlay({ derivation, source, setting, time }: { derivation: Derivation; source: DisplaySource; setting: ParticleSetting; time: number }) {
  const [raw, setRaw] = useState<RawGeometry | null>(null);
  const [tau, setTau] = useState<Float32Array | null>(null);
  const tauVariable = derivation.display?.variables.find((v) => v.name === "IntegrationTime") ?? null;

  useEffect(() => {
    let live = true;
    if (!tauVariable) return;
    Promise.all([loadGeometry(source), loadValues(source, tauVariable.index, null)]).then(([g, v]) => {
      if (!live) return;
      setRaw(g);
      setTau(v);
    }, () => undefined);
    return () => {
      live = false;
    };
  }, [source.key, tauVariable?.index]); // eslint-disable-line react-hooks/exhaustive-deps

  const geometry = useMemo(() => new BufferGeometry(), []);
  useEffect(() => () => geometry.dispose(), [geometry]);
  useEffect(() => {
    if (!raw?.segments || !tau) return;
    const positions = positionsAt(raw.positions, tau, raw.segments, setting.per_line, time * setting.time_scale);
    geometry.setAttribute("position", new BufferAttribute(positions, 3));
    geometry.computeBoundingSphere();
  }, [raw, tau, setting.per_line, setting.time_scale, time, geometry]);

  if (!raw?.segments || !tau) return null;
  return (
    <group position={derivation.display?.origin ?? [0, 0, 0]}>
      <points geometry={geometry} userData={{ helper: false }}>
        <pointsMaterial color="#ffffff" size={PIXELS * setting.size} sizeAttenuation={false} />
      </points>
    </group>
  );
}
