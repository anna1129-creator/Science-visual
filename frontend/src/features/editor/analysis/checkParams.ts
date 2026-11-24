import type { MessageKey } from "@/i18n/messages";
import type { AnalysisParams, ProcessingStep } from "@/lib/api/types";

const MAX_SEEDS = 2000;
const MAX_ISOVALUES = 20;
const MAX_GLYPHS = 50_000;

const NAME = /^[A-Za-z_][A-Za-z0-9_]{0,40}$/;
const MAX_PIPELINE = 10;

/** 처리 단계 검사. */
export function checkStep(step: ProcessingStep): MessageKey | null {
  switch (step.op) {
    case "threshold":
      return step.lower <= step.upper ? null : "analysis.problem.range";
    case "calculator":
      if (!NAME.test(step.name)) return "analysis.problem.name";
      return step.expression.trim() && step.expression.length <= 500 ? null : "analysis.problem.expression";
    case "resample":
      return step.dimensions.every((d) => Number.isInteger(d) && d >= 2 && d <= 256) ? null : "analysis.problem.dimensions";
    case "cell_to_point":
      return null;
  }
}

/** 서버에 보내기 전 검사(서버도 다시 검사한다). 문제가 없으면 null. */
export function checkParams(params: AnalysisParams): MessageKey | null {
  const pipeline = params.pipeline ?? [];
  if (pipeline.length > MAX_PIPELINE) return "analysis.problem.pipeline";
  for (const step of pipeline) {
    const problem = checkStep(step);
    if (problem) return problem;
  }
  switch (params.kind) {
    case "threshold":
      return params.lower <= params.upper ? null : "analysis.problem.range";
    case "contour":
      return params.values.length >= 1 && params.values.length <= MAX_ISOVALUES ? null : "analysis.problem.isovalues";
    case "slice":
      return params.normal.some((v) => v !== 0) ? null : "analysis.problem.normal";
    case "streamlines": {
      const seed = params.seed;
      if (!(Number.isInteger(seed.count) && seed.count >= 1 && seed.count <= MAX_SEEDS)) return "analysis.problem.seedCount";
      if (seed.kind === "sphere" && !(seed.radius > 0)) return "analysis.problem.radius";
      if (params.max_length !== null && !(params.max_length > 0)) return "analysis.problem.maxLength";
      return null;
    }
    case "glyphs":
      return Number.isInteger(params.max_count) && params.max_count >= 1 && params.max_count <= MAX_GLYPHS ? null : "analysis.problem.maxCount";
    case "volume":
    case "surface":
      return null;
  }
}
