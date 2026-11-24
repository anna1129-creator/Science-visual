"use client";

import { useEffect } from "react";
import type { Plane } from "three";
import { analyses } from "@/lib/api/endpoints";
import type { Dataset, SceneObject } from "@/lib/api/types";
import { resolveVariable } from "./colorRange";
import { DisplayObject } from "./DisplayObject";
import { derivationSource } from "./geometryCache";
import { ParticlesOverlay } from "../animation/ParticlesOverlay";
import { useEditor } from "../state/store";
import { useViewport } from "./viewportStore";

const POLL_MS = 1000;

/** 계산 요청 → 끝날 때까지 1초마다 확인. 같은 설정이면 서버가 있던 결과를 준다. */
export function useDerivation(object: SceneObject) {
  const setAnalysis = useViewport((s) => s.setAnalysis);
  const requestRefresh = useViewport((s) => s.requestRefresh);
  const key = JSON.stringify(object.analysis);

  useEffect(() => {
    const analysis = object.analysis;
    if (!analysis) return;
    let live = true;
    let timer: number | undefined;
    setAnalysis(object.id, { derivation: null, error: null });
    const poll = (id: number) => {
      timer = window.setTimeout(async () => {
        try {
          const derivation = await analyses.get(id);
          if (!live) return;
          setAnalysis(object.id, { derivation, error: null });
          if (derivation.status === "processing") poll(id);
          else requestRefresh();
        } catch (error) {
          if (live) setAnalysis(object.id, { derivation: null, error });
        }
      }, POLL_MS);
    };
    analyses
      .request(analysis.dataset_id, analysis.params)
      .then(({ derivation, job }) => {
        if (!live) return;
        setAnalysis(object.id, { derivation, error: null });
        if (job) requestRefresh();
        if (derivation.status === "processing") poll(derivation.id);
      })
      .catch((error) => live && setAnalysis(object.id, { derivation: null, error }));
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [key, object.id]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => () => setAnalysis(object.id, null), [object.id, setAnalysis]);
}

interface Props {
  object: SceneObject;
  dataset: Dataset | undefined;
  wireframe: boolean;
  planes: Plane[];
  onPick: () => void;
}

/** 계산 물체(Threshold · 등값면 · 단면 · 유선 · 화살표 · 볼륨). */
export function AnalysisObject({ object, dataset, wireframe, planes, onPick }: Props) {
  useDerivation(object);
  const derivation = useViewport((s) => s.analyses[object.id]?.derivation ?? null);
  const timeline = useEditor((s) => s.timeline);
  const particles = useEditor((s) => s.scene.animation.particles.find((p) => p.object_id === object.id) ?? null);
  const display = derivation?.display ?? null;
  const source = derivation ? derivationSource(derivation) : null;
  return (
    <>
      {timeline.preview && particles && derivation && source && display?.kind === "lines" ? (
        <ParticlesOverlay derivation={derivation} source={source} setting={particles} time={timeline.time} />
      ) : null}
      <DisplayObject
      object={object}
      source={source}
      origin={display?.origin ?? [0, 0, 0]}
      bounds={display?.bounds ?? null}
      volume={display?.volume ?? null}
      variable={resolveVariable(object.data, dataset, derivation)}
      wireframe={wireframe}
        planes={planes}
        onPick={onPick}
      />
    </>
  );
}
