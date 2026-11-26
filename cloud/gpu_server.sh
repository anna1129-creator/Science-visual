#!/usr/bin/env bash
# 빌린 GPU 서버(RunPod · Vast.ai · Lambda 등, Ubuntu + NVIDIA 드라이버)에서 SVS 꾸러미를 그린다.
#
#   bash gpu_server.sh cloud_package.zip            # 전체
#   bash gpu_server.sh cloud_package.zip 0 239      # 프레임 0~239 만(나눠 그리기 · 다시 그리기)
#
# 끝나면 svs_frames.zip 이 생긴다 → SVS 편집기 타임라인 '최종 영상'에서 그 꾸러미를 고르고 가져오기.
# 이미 그린 프레임은 건너뛰므로, 끊겨도 같은 명령을 다시 돌리면 이어서 그린다.
set -euo pipefail

PACKAGE="${1:?usage: bash gpu_server.sh cloud_package.zip [start end]}"
START="${2:-}"
END="${3:-}"
VERSION="4.5.16"
NAME="blender-${VERSION}-linux-x64"
BASE="https://download.blender.org/release/Blender4.5"
WORK="$(pwd)/svs_work"
mkdir -p "$WORK"
# GPU 자동 종료(SVS 비용 설정 'GPU 자동 종료'와 같은 기본값): 끝나거나 실패하면 SVS_IDLE_MINUTES 분 뒤 서버를 끈다.
# 그 사이에 svs_frames.zip 을 받으세요. 끄지 않으려면 SVS_AUTO_SHUTDOWN=0 bash gpu_server.sh ...
SVS_AUTO_SHUTDOWN="${SVS_AUTO_SHUTDOWN:-1}"
SVS_IDLE_MINUTES="${SVS_IDLE_MINUTES:-20}"
schedule_shutdown() {
  [ "$SVS_AUTO_SHUTDOWN" = "1" ] || { echo "자동 종료 꺼짐: 다 쓰면 GPU 서버를 직접 끄세요(요금이 계속 나감)"; return; }
  local when; when="$(date -u -d "+${SVS_IDLE_MINUTES} minutes" +%FT%TZ 2>/dev/null || echo "+${SVS_IDLE_MINUTES}m")"
  if command -v runpodctl >/dev/null 2>&1 && [ -n "${RUNPOD_POD_ID:-}" ]; then
    nohup bash -c "sleep $((SVS_IDLE_MINUTES * 60)); runpodctl stop pod $RUNPOD_POD_ID" >/dev/null 2>&1 &
    echo "RunPod pod ${RUNPOD_POD_ID} 를 ${when} 에 멈춤(runpodctl stop pod)" | tee "$WORK/shutdown.txt"
  elif [ "$(id -u)" -eq 0 ] || sudo -n true 2>/dev/null; then
    local run=""; [ "$(id -u)" -eq 0 ] || run="sudo"
    if $run shutdown -h "+${SVS_IDLE_MINUTES}" >/dev/null 2>&1; then
      echo "서버를 ${when} 에 끔(shutdown -h)" | tee "$WORK/shutdown.txt"
    else
      echo "자동 종료를 예약하지 못했어요: 공급자 화면에서 직접 끄세요" | tee "$WORK/shutdown.txt"
    fi
  else
    echo "권한이 없어 자동 종료를 못 했어요: 공급자 화면에서 직접 끄세요" | tee "$WORK/shutdown.txt"
  fi
  echo "끈 것을 확인한 뒤 SVS 비용 화면에서 [GPU 끔 확인]을 눌러 주세요."
}
trap schedule_shutdown EXIT

echo "== GPU"
nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv || echo "nvidia-smi not found (CPU only?)"

if [ ! -x "$WORK/$NAME/blender" ]; then
  echo "== Blender $VERSION (SHA-256 확인)"
  if command -v apt-get >/dev/null 2>&1; then
    if [ "$(id -u)" -eq 0 ]; then SUDO=""; elif sudo -n true 2>/dev/null; then SUDO="sudo"; else SUDO=""; fi
    export SUDO
    ${SUDO} apt-get update -qq || true
    ${SUDO} apt-get install -y -qq xz-utils unzip zip libxi6 libxrender1 libxkbcommon0 libsm6 libgl1 >/dev/null || true
  fi
  cd "$WORK"
  curl -fsSLO "$BASE/$NAME.tar.xz"
  curl -fsSL "$BASE/blender-${VERSION}.sha256" -o blender.sha256
  grep " ${NAME}.tar.xz\$" blender.sha256 | sha256sum -c -
  tar -xf "$NAME.tar.xz"
  cd - >/dev/null
fi

python3 -c "import PIL" 2>/dev/null || python3 -m pip install -q pillow || echo "Pillow 를 못 깔아서 자막 없이 그려요"

echo "== 작업 파일 꺼내기"
unzip -o -q "$PACKAGE" 'svs_cloud/*.py' -d "$WORK"

ARGS=("$WORK/svs_cloud/svs_worker.py" "$PACKAGE" --blender "$WORK/$NAME/blender" --device auto --out "$WORK/frames" --retries 1)
[ -n "$START" ] && ARGS+=(--start "$START")
[ -n "$END" ] && ARGS+=(--end "$END")
echo "== 그리기"
python3 "${ARGS[@]}"

echo "== 묶기"
(cd "$WORK" && rm -f ../svs_frames.zip && zip -q -r ../svs_frames.zip frames)
echo "끝: $(pwd)/svs_frames.zip  (보고서: $WORK/frames/worker_report.json)"
