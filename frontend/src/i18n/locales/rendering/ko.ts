import type { renderingEn } from "./en";

export const renderingKo: Record<keyof typeof renderingEn, string> = {
  "render.target": "그릴 곳",
  "render.targetLocal": "이 컴퓨터",
  "render.targetCloud": "클라우드 GPU 용 꾸러미",
  "render.engine": "엔진",
  "render.engineCycles": "Cycles (최종, 경로 추적)",
  "render.engineEevee": "Eevee (미리 보기)",
  "render.device": "장치",
  "render.deviceAuto": "자동 (OptiX → CUDA → CPU)",
  "render.eeveeNote": "Eevee 는 빠른 미리 보기용이에요. 이 컴퓨터에서는 셰이더를 준비하느라 첫 프레임이 1분쯤 걸리고, 그다음부터는 빨라요. 최종 렌더는 Cycles 로 해 주세요.",
  "render.deviceNote": "고른 GPU 종류가 없으면 CPU 로 대신 그리지 않고 멈춰요.",
  "render.cloudNote": "여기서는 그리지 않아요. 장면 메시 · 카메라 · 조명과 작업자 스크립트를 담은 zip 을 GPU 서버용으로 만들어요. 논문과 원본 데이터 파일은 들어가지 않아요.",
  "render.makePackage": "꾸러미 만들기",
  "render.cloudRun": "GPU 서버에서 이렇게 실행하세요:",
  "render.stats": "{engine} · 장치 {device} · 첫 프레임 {first}초 · 다음 프레임 한 장에 {rest}초 · 최대 메모리 {peak} MB (Blender 기준)",
  "render.output.package": "클라우드 꾸러미",
  "step.bundle": "클라우드 꾸러미 만들기",
  "issue.render_device_unavailable": "이 컴퓨터에서 {device} GPU 를 찾지 못했어요. 자동이나 CPU 를 고르거나, GPU 서버에서 그려 주세요.",
};
