/** 볼륨 광선 진행(ray marching). 상자 [-0.5, 0.5]³ 안에서 격자 값을 읽어 색 지도 · 불투명도로 쌓는다.
 *  격자 점 i 는 텍스처 좌표 (i + 0.5) / n 에 있어서, 상자 끝이 첫 · 마지막 격자 점에 맞게 옮긴다. */
export const VOLUME_VERTEX = /* glsl */ `
out vec3 vOrigin;
out vec3 vDirection;
void main() {
  vOrigin = (inverse(modelMatrix) * vec4(cameraPosition, 1.0)).xyz;
  vDirection = position - vOrigin;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
}
`;

export const VOLUME_FRAGMENT = /* glsl */ `
precision highp float;
precision highp sampler3D;
in vec3 vOrigin;
in vec3 vDirection;
out vec4 outColor;
uniform sampler3D uData;
uniform sampler2D uLut;
uniform vec3 uDims;
uniform float uMin;
uniform float uMax;
uniform float uDensity;
uniform float uSteps;

vec2 hitBox(vec3 origin, vec3 dir) {
  vec3 inv = 1.0 / dir;
  vec3 t0 = (vec3(-0.5) - origin) * inv;
  vec3 t1 = (vec3(0.5) - origin) * inv;
  vec3 tmin = min(t0, t1);
  vec3 tmax = max(t0, t1);
  return vec2(max(max(tmin.x, tmin.y), tmin.z), min(min(tmax.x, tmax.y), tmax.z));
}

void main() {
  vec3 dir = normalize(vDirection);
  vec2 hit = hitBox(vOrigin, dir);
  if (hit.x > hit.y) discard;
  hit.x = max(hit.x, 0.0);
  float stepSize = 1.7320508 / uSteps;
  vec4 acc = vec4(0.0);
  for (float t = hit.x; t < hit.y; t += stepSize) {
    vec3 p = vOrigin + dir * t + 0.5;
    vec3 uvw = (p * (uDims - 1.0) + 0.5) / uDims;
    float v = texture(uData, uvw).r;
    if (v != v) continue;
    float s = clamp((v - uMin) / max(uMax - uMin, 1e-30), 0.0, 1.0);
    vec3 color = texture(uLut, vec2(s, 0.5)).rgb;
    float alpha = 1.0 - exp(-uDensity * s * stepSize * 12.0);
    acc.rgb += (1.0 - acc.a) * alpha * color;
    acc.a += (1.0 - acc.a) * alpha;
    if (acc.a > 0.98) break;
  }
  if (acc.a < 0.003) discard;
  outColor = acc;
}
`;
