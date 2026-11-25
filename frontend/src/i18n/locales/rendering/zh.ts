import type { renderingEn } from "./en";

export const renderingZh: Record<keyof typeof renderingEn, string> = {
  "render.target": "渲染位置",
  "render.targetLocal": "本机",
  "render.targetCloud": "云端 GPU 渲染包",
  "render.engine": "引擎",
  "render.engineCycles": "Cycles（最终，路径追踪）",
  "render.engineEevee": "Eevee（预览）",
  "render.device": "设备",
  "render.deviceAuto": "自动（OptiX → CUDA → CPU）",
  "render.eeveeNote": "Eevee 用于快速预览。本机首帧需要约一分钟准备着色器，之后会很快。最终渲染请使用 Cycles。",
  "render.deviceNote": "如果找不到所选类型的 GPU，渲染会停止，而不会悄悄改用 CPU。",
  "render.cloudNote": "这里不进行渲染，而是为 GPU 服务器生成一个 zip，包含场景网格、相机、灯光和工作脚本。不包含论文和原始数据文件。",
  "render.makePackage": "生成渲染包",
  "render.cloudRun": "在 GPU 服务器上运行：",
  "render.stats": "{engine} · 设备 {device} · 首帧 {first} 秒 · 之后每帧 {rest} 秒 · 峰值内存 {peak} MB（Blender 报告）",
  "render.output.package": "云端渲染包",
  "step.bundle": "生成云端渲染包",
  "issue.render_device_unavailable": "本机未找到 {device} GPU。请选择自动或 CPU，或在 GPU 服务器上渲染。",
};
