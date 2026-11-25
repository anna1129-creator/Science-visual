import { useMemo } from "react";
import type { WebGLProgramParametersWithUniforms } from "three";

/**
 * 자라나기 미리 보기: 물체 원점 중심 구(반지름) 밖의 조각을 셰이더에서 버린다.
 * 렌더(Blender)는 구와의 교집합으로 잘린 면까지 그리고, 미리 보기는 바깥만 지운다(잘린 단면은 비어 보임).
 */
export function useGrowClip(radius: number | null | undefined) {
  const uniform = useMemo(() => ({ value: 0 }), []);
  const active = radius !== null && radius !== undefined;
  uniform.value = active ? radius : 0;
  return useMemo(
    () =>
      active
        ? {
            key: "grow",
            onBeforeCompile: (shader: WebGLProgramParametersWithUniforms) => {
              shader.uniforms.growRadius = uniform;
              shader.vertexShader = shader.vertexShader
                .replace("#include <common>", "#include <common>\nvarying vec3 vGrowPos;")
                .replace("#include <begin_vertex>", "#include <begin_vertex>\nvGrowPos = position;");
              shader.fragmentShader = shader.fragmentShader
                .replace("#include <common>", "#include <common>\nvarying vec3 vGrowPos;\nuniform float growRadius;")
                .replace("#include <clipping_planes_fragment>", "#include <clipping_planes_fragment>\nif (length(vGrowPos) > growRadius) discard;");
            },
            customProgramCacheKey: () => "svs-grow",
          }
        : { key: "full" },
    [active, uniform],
  );
}
