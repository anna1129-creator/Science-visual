import type { renderingEn } from "./en";

export const renderingJa: Record<keyof typeof renderingEn, string> = {
  "render.target": "レンダリング先",
  "render.targetLocal": "このコンピューター",
  "render.targetCloud": "クラウド GPU 用パッケージ",
  "render.engine": "エンジン",
  "render.engineCycles": "Cycles（最終、パストレーシング）",
  "render.engineEevee": "Eevee（プレビュー）",
  "render.device": "デバイス",
  "render.deviceAuto": "自動（OptiX → CUDA → CPU）",
  "render.eeveeNote": "Eevee は素早いプレビュー用です。このコンピューターでは最初のフレームでシェーダーの準備に約 1 分かかり、その後は速くなります。最終レンダリングには Cycles を使ってください。",
  "render.deviceNote": "選んだ種類の GPU が見つからない場合、CPU で代わりに描かずに停止します。",
  "render.cloudNote": "ここではレンダリングしません。シーンのメッシュ・カメラ・照明と作業スクリプトを入れた zip を GPU サーバー用に作ります。論文と元のデータファイルは含みません。",
  "render.makePackage": "パッケージを作る",
  "render.cloudRun": "GPU サーバーで次を実行してください：",
  "render.stats": "{engine} · デバイス {device} · 最初のフレーム {first} 秒 · 以降 1 枚 {rest} 秒 · 最大メモリ {peak} MB（Blender の報告）",
  "render.output.package": "クラウド用パッケージ",
  "step.bundle": "クラウド用パッケージを作る",
  "issue.render_device_unavailable": "このコンピューターに {device} GPU が見つかりません。自動か CPU を選ぶか、GPU サーバーでレンダリングしてください。",
};
