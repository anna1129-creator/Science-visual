# 렌더링 고도화 — 현재 상태 진단과 수정 계획

작성일: 2026-11-25 · 대상: `backend/app/render/`, `frontend/src/features/render/`, `frontend/src/features/editor/animation/`
요청: 4K UHD 과학 다큐멘터리 수준 영상, Blender(과학 구조) + AI 영상(보조), 클라우드 GPU 최종 렌더, 장면별 · 부분 재렌더링, 과학적 근거 연결.

---

## 0. 먼저 바로잡을 사실

| 요청서의 전제 | 실제 코드 |
|---|---|
| "Blender 와 AI 영상 생성 API 를 함께 사용하고 있다" | **AI 영상 생성 API 를 부르는 코드는 없습니다.** 저장소 전체에 바깥 서비스로 요청을 보내는 코드가 없고, 어시스턴트도 규칙 기반(외부 전송 없음)입니다. |
| "일부 장면 생성까지 구현" | 장면은 **프로젝트마다 하나**(물체 트리 + 타임라인 하나)입니다. 여러 장면(컷)을 이어 붙이는 구조는 없습니다. |
| Blender 렌더 | Cycles **CPU 전용**입니다. GPU(CUDA · OptiX) · Eevee 코드는 없습니다. |

**전제 바뀜(11/25)**: "AI 에게 내용을 보여줘도 된다." 그래서 앱이 AI 서비스(Claude API, AI 영상 API)에 직접 연결하는 쪽으로 계획을 바꿨습니다. 대신 세 가지를 지킵니다.

1. **보낸 내용 기록**: AI 로 보낸 글 · 그림 · 파일 이름, 받은 결과, 시각, 비용을 프로젝트마다 남깁니다.
2. **원문 대조**: AI 가 논문에서 뽑은 값은 인용 문장이 PDF 글자에 그대로 있을 때만 받습니다(없으면 버림).
3. **AI 결과는 근거가 아님**: AI 가 만든 영상 · 그림은 컷의 근거 칸(데이터 · 계산 · 논문 값)을 채울 수 없습니다.

남은 부딪힘은 **비용**입니다. 클라우드 GPU 와 AI 영상 API 는 유료이고, 지금까지는 "돈 드는 선택은 하지 않는다"로 진행했습니다. 8장에서 결정을 받아야 2단계(클라우드)와 5단계(AI 영상)를 시작할 수 있습니다.

---

## 1. 지금 구조

```
backend/app/render/
  router.py        렌더 요청 API · 설정 검사 · 결과 파일 내려받기(목록에 있는 이름만)
  schemas.py       RenderSettings: 1080p · 2k · 4k · 직접, mp4 · png · tiff, 표본 1~4096, 잡음 제거 켬/끔,
                   그림자 · 계단 현상 · 평면/조명 음영 · 투명 배경 · 원근/정사영
  models.py        Render 한 줄(project_id, job_id, status, settings, scene_revision, report, outputs, error)
  pipeline.py      작업 3단계: 꾸러미 → Blender(한 프로세스가 모든 프레임) → ffmpeg(H.264 CRF 18, 4:2:0)
  package.py       저장된 장면 → package.json + 메시 조각(npz). 데이터 값 · 색 지도 · 카메라 · 프레임별 상태
  blender_script.py Blender 안에서: 메시 만들기, 색 지도 표, 세계(배경 + 주변광), 해 조명, 카메라, 프레임마다 렌더
  timeline.py      키프레임 보간(카메라 · 물체 · 색 범위), 데이터 시각 맞추기(보간 없음)
  geometry.py      구 · 관 · 화살표 · 상자 · 나선 메시(numpy)
  particles.py     유선 위 입자
  colors.py        색 지도 표(화면 파일과 같은지 테스트)
backend/app/chiral/builders.py   카이랄 구조 메시(화면 · 렌더가 같은 함수, 6-1)
backend/app/jobs/runner.py       작업 실행기(단계 · 진행률 · 취소, 서버 안 스레드)
frontend/src/features/editor/animation/   타임라인 · 미리 보기(three.js) · 렌더 창
frontend/src/features/render/             렌더 대기열 페이지
```

---

## 2. 요구 기능과 지금 상태

| # | 요구 | 지금 | 판단 |
|---|---|---|---|
| 1 | Eevee 저해상도 미리 보기 | 없음. 미리 보기는 브라우저 three.js 타임라인 미리 보기 | 새로 — 이 노트북 Eevee 측정은 4장 |
| 2 | Cycles 최종 렌더 | 있음(CPU) | 수정 — 장치 선택(CPU · CUDA · OptiX) |
| 3 | 장면별 렌더 설정 | 렌더 요청마다 설정 하나. 장면(컷) 개념 없음 | 새로 — 컷 목록 + 컷별 설정 |
| 4 | 해상도 · 표본 수 | 있음(4K · 표본 4096 까지) | 유지 + 적응형 표본(noise threshold) 추가 |
| 5 | 잡음 제거 | 켬/끔만(기본 OIDN) | 수정 — OIDN · OptiX 고르기, 알베도 · 법선 사용 |
| 6 | GPU 메모리 확인 | 없음 | 새로 — Blender 렌더 통계의 최대 메모리 + `nvidia-smi` |
| 7 | 장면별 예상 비용 | 없음 | 새로 — 측정 초/프레임 × 프레임 수 × 시간당 요금(사용자가 넣음) |
| 8 | 프레임 단위 작업 나누기 | 없음. 한 Blender 프로세스가 전 프레임 | 새로 — 구간(chunk) 작업 |
| 9 | 실패 자동 재시도 | 없음. 실패하면 작업 전체 실패 | 새로 — 구간 단위 재시도 |
| 10 | 특정 장면 · 프레임만 재렌더 | 없음. 끝나면 프레임 이미지를 지움 | 새로 — 프레임 보관 + 빠진 프레임만 |
| 11 | 최종 4K 영상 자동 합성 | 컷 하나를 MP4 로 묶기만 | 새로 — 컷 이어 붙이기 · 장면 전환 · 자막 · 마스터 형식 |

과학적 근거 연결(요청 7장): 값 단위 출처는 6-1 에서 카이랄 구조에 넣었습니다(문헌 · 쪽 · 원문 문장 · 출처가 말하는 값). **컷 단위**(그림 번호 · 설명 · 데이터/계산 연결 · 개념도 여부 · 전문가 확인 상태)는 아직 없습니다.

---

## 3. 유지 · 수정 · 새로 만들 것

**유지** (과학적 정확성의 바탕이라 바꾸지 않음)

- 꾸러미 방식: 장면 → 메시 · 값 · 카메라를 파일로 만든 뒤 Blender 가 그대로 그림. 같은 꾸러미를 어느 컴퓨터(노트북 · 클라우드)에서 그려도 결과가 같습니다.
- 모양은 서버 한 곳에서 만듦(데이터 메시 · 카이랄 구조). 화면 · 렌더 · 계산이 같은 좌표를 씁니다.
- 데이터 색은 화면과 같은 색 지도 표 + Standard 보기 변환(톤 매핑 없음). 평면 음영 픽셀이 재질 색과 같다는 테스트가 있습니다.
- 데이터 시각은 보간하지 않음(실제 단계만 보여 줌).
- Blender 를 `--factory-startup --disable-autoexec` 로 실행(우리 스크립트만).

**수정**

- `blender_script.setup_render`: 장치 고르기(OPTIX → CUDA → CPU, 실제로 쓴 장치를 보고서에), 적응형 표본, 잡음 제거 방식, 빛 경로 수, 시작 · 끝 프레임 인자.
- `blender_script.setup_world` · `setup_suns`: 지금은 해 + 단색 주변광이라 금속 반사가 밋밋합니다 → 조명 틀(3점 면광원, 스튜디오 반사판, 바닥 그림자 받이) 추가.
- 재질: Principled 기본값 → 금 · 은은 측정 굴절률(n, k)로 Metallic BSDF 의 물리 도체 모드(6-2 의 Johnson & Christy 표와 같은 자료).
- 카메라: 피사계 심도(초점 물체 · 조리개 값), 움직임 흐림, 궤도 · 돌리 경로 틀.
- `pipeline.step_render`: 한 프로세스 전 프레임 → 구간 작업. 프레임을 지우지 않고 보관.
- 출력: 8비트 H.264 하나 → 마스터(ProRes 422 HQ 또는 H.265 10비트) + 배포용 H.264, 이미지는 PNG 16비트 · EXR.

**새로**

- 컷(장면) 목록과 컷별 근거 정보, Render Job Manager(작업 + 구간), 비용 추정, GPU 메모리 기록, 컷 이어 붙이기, 클라우드에서 꾸러미를 그리는 작업자 스크립트, Blender 프로젝트(.blend) · 에셋 묶기.

---

## 4. 측정한 성능과 화질 문제

측정 환경: 이 노트북(Intel i5-L16G7, AVX 없음, 내장 그래픽), Blender 4.5.16 LTS. 2026-11-25 측정.

| 측정 | 결과 |
|---|---|
| Cycles 장치 목록(OptiX · CUDA · HIP · oneAPI) | 모두 CPU 하나만 보임 → GPU 렌더 불가 |
| Cycles CPU, 960 × 540, 표본 32, 금 구 + 면광원 | 프레임당 27.5 초 |
| Eevee(EEVEE Next), 960 × 540, 표본 16, 같은 장면 | 첫 프레임 65 ~ 87 초(셰이더 준비), 그다음 프레임 **2.5 초** |
| 지금 렌더 흐름 그대로, 카이랄 장면(헬리코이드 + 나노입자 나선 + 원편광, 삼각형 70,624개), 640 × 360, 표본 16, 잡음 제거 | 작업 전체 23.5 초(꾸러미 · Blender 시작 · 렌더 · 저장) |
| Phase 4 기록: 320 × 180, 표본 4, 데이터 장면 | 프레임당 1.4 초 |

추정(측정값에서 화소 수 · 표본 수에 비례한다고 본 값, 실제는 장면마다 다름):

- 4K(3840 × 2160)는 960 × 540 의 16배 화소입니다. 이 노트북 Cycles 로 표본 32 면 프레임당 약 7 분, 최종 품질(표본 256 ~ 512 + 잡음 제거)이면 **프레임당 약 1 ~ 2 시간**입니다.
- 30 초 · 30 fps(900 프레임)는 이 노트북으로 몇 주가 걸립니다. **최종 4K 는 GPU 가 꼭 필요합니다.**
- Eevee 는 이 노트북에서 실제로 돌아가므로 **저해상도 미리 보기는 이 노트북에서 무료로** 할 수 있습니다(첫 프레임 준비 시간만 감안).
- GPU 속도는 지어내지 않고 2단계에서 같은 꾸러미로 잽니다.

화질 문제(코드에서 확인):

1. **조명**: 해(방향광) + 위아래 두 색 주변광뿐입니다. 면광원 · 반사판 · 환경 반사가 없어 금속이 어둡고 밋밋합니다(화면에서도 같은 문제를 6-1 에서 고침).
2. **재질**: 모든 물체가 같은 Principled 셰이더 기본값입니다. 금 · 은의 실제 반사 색이 아닙니다.
3. **카메라**: 피사계 심도 · 움직임 흐림이 없고, 키 보간은 선형 · 부드럽게 두 가지입니다.
4. **색 관리**: Standard 고정. 데이터 색에는 맞지만, 구조 장면의 영화 같은 명암(AgX · 필름 룩)은 못 씁니다.
5. **출력**: 8비트 4:2:0 H.264 하나. 색보정 · 편집용 마스터가 없습니다.
6. **작업**: 한 프로세스가 모든 프레임을 그려 중간에 실패하면 처음부터입니다. 프레임을 지워서 일부만 다시 그릴 수 없습니다.

---

## 5. 단계별 계획 — 바꿀 코드 · 실행 · 테스트

각 단계는 테스트가 통과해야 다음으로 갑니다. 비용이 드는 단계는 ★.

### 1단계 진단 — 이 문서

### 2단계 GPU 장치 선택 · 측정 도구 · 클라우드 시험 렌더 (★ 클라우드 부분만)

바꿀 코드
- `blender_script.setup_render`: `settings["device"]` = `auto | cpu | cuda | optix`. auto 는 OPTIX → CUDA → CPU 순으로 장치가 있으면 쓰고, 실제 쓴 장치 이름을 `SVS_DEVICE ...` 로 출력 → 보고서.
- 프레임마다 Blender 렌더 통계(`Mem: … Peak …`)를 읽어 최대 메모리를 기록.
- `tools/render_bench.py`(새): 같은 꾸러미를 해상도 · 표본 조합으로 한 장씩 그려 초/프레임 · 최대 메모리 표를 만듦.
- `tools/svs_worker.py`(새, 클라우드에서 실행): 꾸러미 zip + 구간(frame_start · frame_end)을 받아 그리고, 이미 있는 프레임은 건너뜀. 결과 프레임 · 로그 · 장치 · 메모리를 폴더에 씀.

실행
```
# 이 노트북(무료): CPU 로 측정
backend\.venv\Scripts\python tools\render_bench.py --project 8 --sizes 960x540,1920x1080 --samples 32,128
# 클라우드(GPU): 꾸러미만 올리고
python svs_worker.py package.zip --start 1 --end 24 --device optix --out frames/
```
테스트
- pytest: 장치 설정 검사, 렌더 통계 줄 읽기, 작업자 스크립트가 있는 프레임을 건너뛰는지(가짜 Blender 로).
- Blender 실제 테스트: `device=auto` 가 이 노트북에서 CPU 로 떨어지고 보고서에 `CPU` 가 적히는지.
- 클라우드: 같은 꾸러미의 GPU 결과와 CPU 결과 픽셀 차이(평면 음영은 같아야 함), 초/프레임 · VRAM 표.

#### 2단계 결과 (2026-11-25, 이 노트북 부분 완료 · 클라우드 시험은 GPU 대여 뒤)

구현한 것
- `RenderSettings` 에 `engine`(cycles · eevee) · `device`(auto · cpu · cuda · optix) · `target`(local · cloud_package).
- `blender_lib.py`(새, 표준 라이브러리만): 장치 고르기(auto = OptiX → CUDA → CPU, **직접 고른 GPU 가 없으면 CPU 로 대신하지 않고 멈춤**), Blender 렌더 줄의 최대 메모리(Peak) 읽기, 프레임 구간, 다 그린 프레임 판단, 프레임 시간 요약(첫 프레임 따로).
- `blender_script.py`: Eevee 엔진(판마다 다른 이름 자동), GPU 켜기, `--start · --end · --device · --skip-existing`, 프레임을 `tmp_` 이름으로 그린 뒤 이름 바꾸기(도중에 꺼져도 깨진 프레임이 남지 않음), 프레임마다 걸린 초.
- 렌더 보고서 `render_stats`: 엔진 · 실제 쓴 장치 · 장치 이름 · 첫 프레임 · 다음 프레임 평균 · 최대 메모리(Blender 기준).
- 클라우드 꾸러미(`target=cloud_package`): 그리지 않고 `cloud_package.zip`(package/ + blender_script.py + blender_lib.py + svs_worker.py + README). 이 컴퓨터에 Blender 가 없어도 만들어짐. 논문 · 원본 데이터 파일은 들어가지 않음.
- `svs_worker.py`(새, 표준 라이브러리만, GPU 서버에서 실행): zip 안전하게 풀기(절대 경로 · `..` 거부), 구간 렌더, 이미 그린 프레임 건너뛰기, 실패 시 다시 돌기(`--retries`, 다 그린 프레임은 그대로), 장치가 없으면 다시 돌지 않고 멈춤, `nvidia-smi` 로 1초마다 GPU 메모리 최댓값, `worker_report.json`.
- 화면: 렌더 창에 그릴 곳 · 엔진 · 장치, 렌더 대기열에 측정 한 줄과 클라우드 실행 명령, 꾸러미 내려받기.

테스트(서버 15개 추가): 장치 고르기 규칙, 메모리 줄 형식 3가지, 프레임 구간 · 빈 파일 · tmp 파일, 설정 검사, 가짜 Blender 로 작업자(구간 · 보고서 · 한 번 실패 뒤 빠진 프레임만 다시 · 장치 없음이면 멈춤 · 가짜 nvidia-smi 로 GPU 메모리 · 위험한 zip 거부), 클라우드 꾸러미 API(파일 목록 · 4K · 장치 값), **실제 Blender**: 자동 장치 → CPU 와 프레임 2개 시간, OptiX 직접 선택 → `render_device_unavailable`, Eevee 렌더, 꾸러미를 작업자로 실제 그린 뒤 프레임 하나를 지우고 다시 돌리면 그 프레임만 그림.

클라우드에서 할 일(GPU 를 빌린 뒤): 같은 꾸러미를 RTX 4090 에서 `--device optix` 로 그려 `worker_report.json` 의 초/프레임 · GPU 메모리를 이 표에 채운다.

### 3단계 대표 장면 1개 4K (★ 최종 4K 만)

- 장면: Kuzyk 2012 금 나노입자 나선(오른손 · 왼손 나란히) + 원편광 빛. 근거: Nature 483, 311, Fig. 1a, p.312(6-1 견본).
- 이 노트북: 960 × 540 미리 보기로 구도 · 조명 확정 → 클라우드: 3840 × 2160, 30 fps.
- 테스트: 보고서에 해상도 · 표본 · 장치 · 초/프레임 · 최대 메모리 · 근거가 남는지, 화면 미리 보기와 같은 카메라인지(프레임 0 비교).

### 4단계 카메라 · 조명 · 재질 · 애니메이션 (이 노트북에서 무료로 가능)

바꿀 코드
- `schemas.py`(장면): `Camera`/`CameraKey` 에 `focus_distance` · `f_stop` · `focus_object`, 키 보간 `ease_in_out · bezier`.
- `package.py` · `blender_script.py`: 조명 틀(`studio_3point`, `rim`, `soft_box`), 그림자 받이 바닥, 움직임 흐림.
- 재질: `material.preset = "au_measured" | "ag_measured" | "glass" | "dna"` → Blender 물리 도체(측정 n, k).
- 색 관리: 컷 종류가 "구조 · 개념도"이면 AgX 허용, "데이터 색 지도"가 들어간 컷은 Standard 고정(보고서에 기록).
테스트: 측정 n, k 를 파장별로 넣었는지, 데이터 컷에서 AgX 를 거부하는지, 피사계 심도 값이 Blender 카메라에 그대로 들어가는지(꾸러미 검사).

진행(2026-11-25)
- 됨: 측정 n, k 금속(Au · Ag Johnson & Christy, Pd · Pt Rakić), 실리카 유리(굴절률 1.45), 영화 같은 연출(`look = cinematic`: AgX, 그라데이션 배경, 스튜디오 반사, 주광 · 윤곽광, 멀어질수록 사라지는 광택 바닥, 초점 밖 빛 알갱이, 안개, 빛 번짐, 주변 어둡게, 피사계 심도). 데이터 색 지도 장면은 거부.
- 됨: 연출 조명 · 반사판은 빛 연결(light linking)로 과학 물체만 비춘다(바닥에 조명이 비쳐 하얀 덩어리가 생기던 문제).
- 됨: 헬리코이드 `core = hollow`(금속을 녹여 낸 실리카 주형), 일반 도형 재질 `measured_metal`(씨앗 같은 공도 측정 금속).
- 됨: 자막 · 제목(`animation.captions`). 렌더 뒤 그림 위에 얹고(한글 글꼴을 찾아 씀), 클라우드 작업도 같은 파일로 얹되 두 번 얹지 않는다.
- 됨: 장면 범위(조명 · 바닥)는 모든 프레임에서 보이는 물체를 합쳐 계산(나중에 나타나는 물체도 조명 안).
- 대표 과정 장면: `examples/jacs2024_silica_mould.py` — Ha et al., JACS 2024, 146, 30741 그림 1 모식도(금 헬리코이드 → 실리카 코팅 → 금 녹이기 → 씨앗 → Ag 성장 → 실리카 제거 → Pd · Ag · Pt). 시간 · 씨앗 크기는 논문 값이 아니라고 자막에 적음.
- 됨(11/25 사용자 확인 반영): 헬리코이드 틀을 논문 그림 1 모양으로 다시 만듦 — 면마다 바람개비 틈 4개(가운데를 offset 만큼 비켜 감)가 덩어리 4개로 나누고, 모서리에서는 비스듬한 틈이 옆면 틈과 이어짐. 기본은 곧은 틈(twist · tilt 0). 432 대칭 · 카이랄은 격자 위 부호 거리로 시험.
- 됨: 자라나기 키(`tracks[].grow`): 물체 원점 중심 구 안쪽만 보임(Blender Boolean 교집합, 편집 화면은 셰이더로 바깥을 지움). 금 녹이기 = 줄어드는 구 → 둥근 씨앗, Ag 성장 = 커지는 구 ∩ 주형 모양 → 처음엔 둥글다가 주형을 채움(논문 그림 3 · 4).
- 됨: GPU 를 연결하면 바로 쓰기 — 자동 장치가 NVIDIA OptiX → CUDA → AMD HIP → Intel oneAPI → Apple Metal → CPU 순서로 고름. 렌더 창 [GPU 확인](`GET /render/gpus`, Blender 로 찾음) · [최종 품질] 버튼. 영화 연출은 적응 표본(잡음 0.01) · 투과 12 · 전체 16 번 튐.
- 남음: 초점 · 조리개 직접 지정, 움직임 흐림, 키 보간 종류.

### 5단계 AI 영상과 Blender 영상 합치기 (★ API 요금)

바꿀 코드
- `backend/app/ai_video/`(새): 영상 API 를 한 모양으로 감싼 연결부. `generate(prompt, seconds, size, seed, reference_image=None) → 영상 파일`. 제공사는 설정으로 고르고, 키는 이 컴퓨터의 `.env`(저장소 밖)에만 둡니다.
- 요청마다 기록: 보낸 프롬프트 · 참고 이미지 해시, 제공사 · 모델, 길이, 비용, 받은 파일 해시.
- 받은 영상은 "보조 영상 층"으로만 컷에 놓습니다: `ai_generated = true`, 화면 · 최종 영상에 "AI 생성 · 과학적 근거 아님" 표시. 배경 · 장면 전환 · 분위기 컷에만 놓을 수 있고, 과학 구조 컷의 근거 칸을 채우려 하면 거부합니다.
- 과학 구조가 보이는 장면을 AI 영상에 참고 이미지로 넣는 것은 막습니다(AI 가 구조를 바꿔 그릴 수 있어서). 넣으려면 그 컷 전체가 개념도로 바뀝니다.
- 무료 대안: Blender 안에서 만드는 배경(부피 안개 · 빛 입자 · 흐린 빛망울)은 API 없이 바로 됩니다.

테스트: 가짜 제공사로 연결부 · 기록 · 비용 계산, AI 층이 근거 칸을 채우지 못하는지, 키가 저장소 · 로그 · 보고서에 찍히지 않는지.

### 5-1 Claude 의 자리 (★ API 요금)

Claude 는 영상을 만들지 않습니다. 이 시스템에서 Claude 가 맡을 수 있는 일:

| 일 | 방법 | 정확성 장치 |
|---|---|---|
| 논문 읽기(6-3) | PDF 를 문서로 보내고 인용(citations)을 켬 → 값마다 쪽 번호와 인용 문장이 붙어 옴 | 인용 문장을 이 컴퓨터의 PDF 글자와 대조, 다르면 버림. 사용자가 체크한 값만 장면에 |
| 컷 목록 · 촬영 계획 초안 | 구조화 출력(JSON)으로 컷 · 카메라 · 길이 · 근거 칸 초안 | 근거 칸은 논문 대조를 통과한 값만. 초안은 사용자가 고침 |
| 렌더 검토 | 렌더 프레임과 논문 그림을 함께 보여 주고 차이를 적게 함 | 참고 의견으로만 기록, 확인 상태(전문가 확인)는 사람만 바꿈 |

연결 방법: Anthropic 콘솔(platform.claude.com)의 **API 키**. claude.ai 구독(Pro · Max) 로그인은 다른 앱에서 쓸 수 없습니다(아래 8장).

### 6단계 장면별 렌더 · 부분 재렌더 (이 노트북에서 무료로 가능)

- 컷 목록(`Shot`) + Render Job Manager(6장). 프레임은 `renders/<job>/frames/` 에 남기고, 설정 해시가 같으면 있는 프레임을 다시 쓰지 않습니다.
- 테스트: 구간 나누기 계산, 상태 전환(PENDING → RUNNING → COMPLETED / FAILED), 구간 하나를 일부러 실패시켜 그 구간만 다시 도는지, "프레임 120~150 만 다시" 요청 시 그 프레임만 지우고 다시 그리는지.

### 7단계 최종 4K 합성 (이 노트북에서 무료로 가능)

- ffmpeg: 컷 순서대로 이어 붙이기, 컷 사이 전환(xfade), 근거 자막(문헌 · 그림 번호), 마스터(ProRes 422 HQ 또는 H.265 10비트) + 배포용 H.264.
- 색보정 LUT 는 데이터 색 지도가 없는 컷에만.
- 테스트: 길이 = 컷 길이 합 − 전환 겹침, 해상도 · fps · 색 깊이 확인(ffprobe), 데이터 컷 픽셀 색이 바뀌지 않았는지.

### 8단계 Blender 프로젝트 · 에셋 묶기 (이 노트북에서 무료로 가능)

- 컷마다 `.blend`(꾸러미에서 만든 장면 그대로 저장) + 측정 자료 · 색표 · 근거 목록(manifest.json: 파일 해시 · 프로그램 버전).
- 테스트: 묶음을 풀어 Blender 로 다시 열면 같은 프레임 0 이 나오는지.

---

## 6. Render Job Manager 설계

```
render_jobs                                   render_chunks
  id                                            id
  project_id                                    job_id → render_jobs.id
  shot_id          (컷)                          frame_start, frame_end
  scene_revision   (그릴 때 장면 판)              status: PENDING | RUNNING | COMPLETED | FAILED
  frame_start, frame_end                        attempts, max_attempts(기본 2)
  render_engine    CYCLES | EEVEE                device (실제 쓴 장치)
  resolution       [w, h]                        render_time (초)
  samples                                       peak_memory_mb
  gpu_type         cpu | rtx4090 | rtx5090 | l40s | …   error_log (마지막 40줄)
  settings_hash    (같은 설정이면 프레임 다시 씀)     started_at, finished_at
  job_status       PENDING | RUNNING | COMPLETED | FAILED (+ 지금 있는 CANCELLED)
  render_time      (구간 합)
  estimated_cost   (시작 전 추정) · actual_cost (끝난 뒤)
  output_path
  error_log
```

- 작업 상태 = 구간 상태의 합: 구간이 하나라도 RUNNING 이면 RUNNING, 모두 COMPLETED 면 COMPLETED, 재시도까지 실패한 구간이 있으면 FAILED.
- **실패하면 완료된 구간의 프레임은 그대로 두고, 실패한 구간만 PENDING 으로 되돌려 다시 돕니다.** 재시도 대상: Blender 비정상 종료 · 메모리 부족(재시도 때 타일 크기를 줄임). 설정 오류는 재시도하지 않습니다.
- 예상 비용 = 프레임 수 × (측정 초/프레임) ÷ 3600 × 시간당 요금 + 시작 준비 시간 × 요금. 요금은 바뀌므로 코드에 넣지 않고 설정 화면에서 GPU 종류마다 사용자가 넣습니다. 측정값이 없으면 "추정 불가"로 둡니다(지어내지 않음).

---

## 7. 과학적 근거 — 컷 단위

```
Shot
  title, order, duration
  source:      문헌, 그림 번호(Figure), 쪽, 원문 문장
  description: 과학적 설명
  evidence:    dataset_id · 계산(derivation) id · 카이랄 구조 출처들   (실제 데이터 또는 계산 결과)
  conceptual:  true / false   (개념도면 화면 · 영상에 "개념도" 표시)
  ai_layers:   AI 영상 층 목록 (근거 칸을 채울 수 없음)
  verification: unverified | self_checked | expert_verified (+ 확인한 사람 · 날짜 · 메모)
```

- 렌더 보고서와 최종 영상의 자막 · 끝 장면에 이 정보를 그대로 씁니다.
- "논문에 보고된 구조"(출처 kind = preset · paper)와 "추정 · 개념"(estimate · user · 개념도 모양)을 컷마다 나눠 보여 줍니다.

---

## 8. Claude 계정으로 연결하기

**일반 유료 claude.ai 아이디(Pro · Max)를 앱에 넣어 쓰게 만들 수는 없습니다.** Anthropic 문서 그대로:

> Unless previously approved, Anthropic does not allow third party developers to offer claude.ai login or rate limits for their products, including agents built on the Claude Agent SDK. Use the API key authentication methods … instead.
> — https://code.claude.com/docs/en/agent-sdk/overview

- 앱은 **API 키**로 연결합니다. 사용자마다 자기 키를 넣게(설정 화면 → 이 컴퓨터에만 저장) 만들 수 있습니다.
- API 사용료는 claude.ai 요금제에 청구되지 않습니다(콘솔 조직의 크레딧).
- 다만 **Max · Ultra · Team 요금제에는 매달 API 크레딧**이 들어 있습니다(Max 100 달러, Ultra 200 달러, Team 최대 500 달러. Free · Pro · Enterprise 는 없음). claude.ai 설정 → 결제에서 콘솔 조직과 이으면 그 크레딧으로 이 앱의 API 키를 쓸 수 있습니다. 크레딧은 다음 달로 넘어가지 않습니다.
  — https://platform.claude.com/docs/en/about-claude/api-credits-for-subscribers

## 9. 결정이 필요한 것

1. **비용**: 클라우드 GPU(시간당 요금) · AI 영상 API(초당 요금) · Claude API(토큰 요금)를 쓸지, 쓴다면 한 달 한도.
2. **클라우드 GPU 연결 방식**
   - (가) 꾸러미 옮기기: "클라우드용 꾸러미 내보내기" zip 을 사용자가 GPU 서버에 올려 `svs_worker.py` 로 그리고, 프레임을 받아 "프레임 가져오기"로 넣습니다. 앱에 클라우드 키를 두지 않습니다.
   - (나) 앱이 클라우드 제공사 API 에 직접 연결해 서버를 켜고 끄며 꾸러미를 보냅니다. 편하지만 클라우드 키를 이 컴퓨터에 둡니다.
3. **AI 영상 제공사**: 어느 회사 API 를 쓸지(요금 · 해상도 · 길이 확인 뒤).
4. **Claude API**: 논문 읽기 · 컷 목록 초안에 쓸지, 키는 누가 넣을지(내 키 하나 / 사용자마다 자기 키).

## 10. 높은 수준의 영상에 더 필요한 것

| 분야 | 필요한 것 | 지금 | 비용 |
|---|---|---|---|
| 계산 장치 | GPU(최종 4K) | CPU 만 | 클라우드 요금 |
| 조명 · 반사 | HDRI 환경 지도(무료 CC0 자료를 한 번 받아 저장), 면광원 조명 틀 | 해 + 단색 | 무료 |
| 재질 | 측정 굴절률 금속(금 · 은), 유리 · 물 · 유기물 재질 틀 | 기본 셰이더 | 무료 |
| 실제 구조 · 데이터 | 결정 구조(CIF) · 분자(PDB) · 계산 결과(CD 스펙트럼 · FDTD 장) | 분자 · VTK · 카이랄 모형 | 무료(공개 DB · 6-2 계산) |
| 카메라 연출 | 피사계 심도, 움직임 흐림, 천천히 다가가기 · 돌아보기 경로, 초점 옮기기 | 키프레임 위치만 | 무료 |
| 색 · 화질 | 16비트 · EXR 렌더, AgX(구조 컷), 색보정 LUT, 10비트 마스터 | 8비트 H.264 | 무료 |
| 편집 | 컷 이어 붙이기, 장면 전환, 제목 · 이름표 · 축척 막대 · 출처 자막 | 컷 하나 | 무료 |
| 소리 | 내레이션 원고 · 음성, 배경 음악 · 효과음(사용 허락 확인) | 없음 | 음성 · 음원에 따라 |
| 보조 영상 | AI 영상(분위기 · 전환), Blender 부피 효과 | 없음 | AI API 요금 |
| 검토 | 컷마다 근거 확인, 전문가 확인 기록 | 값 단위 출처(6-1) | 사람 시간 |


## 11. 품질 점검(2026-11-25) — 원인 · 고친 코드 · 설정

대표 장면: Ha 외 JACS 2024 과정 영상의 "주형 안 Ag 성장"(14 초). 유리 · 금속 · 자라나기가 겹쳐 가장 나빴다.

| 항목 | 본 결과 | 원인 종류 | 고친 곳 · 값 |
|---|---|---|---|
| 1 모델 정확성 | 한 변 150 nm · 껍질 22 nm · 각진 껍질 · 틈 모양이 그림 1 과 다름 | 모델링 | 그림 1 바람개비 틈 + 모서리 틈(`builders.helicoid_sdf`), 예시 줄거리 한 변 190 · 껍질 50(TEM 축척 막대로 잼) · 틈 20(본문 10–20 nm), 둥근 껍질 `shell_shape=rounded`(SHELL_ROUND 0.6) |
| 1 메시 정밀도 | 격자 110 칸 ≈ 2.6 nm, 4K 가까이서 계단 우려 | 설정 | 최종 프로필은 헬리코이드 격자 160(`package.FINAL_HELICOID_RESOLUTION`) |
| 2 원자 · 분자 | 이 장면에는 없음 — 따로 점검 필요 | — | — |
| 3 재질 | 금속은 측정 n,k 물리 도체(맞음). Eevee 에서는 금이 검게, 유리가 불투명 | 엔진 | 미리 보기를 Eevee → 저해상도 Cycles + 잡음 제거로 |
| 4 조명 · 반사 | 바닥에 조명 원판이 비쳐 큰 흰 덩어리, 유리 모서리 네온 | 설정 | 빛 연결(조명 · 반사판은 과학 물체만), 조명 `visible_camera=False`, 번짐 threshold 0.9→1.2 · mix −0.6→−0.8 |
| 4 굴절 | 유리 안이 어둡고 거침 | 설정 + GPU | 반사 횟수 전체 16 · 투과 12 · 유리 8 · 투명 16, caustics 끔, `blur_glossy` 0.5 |
| 5 카메라 | 키마다 멈췄다 출발(smoothstep 구간마다) | 애니메이션 코드 | `interpolation=spline`: 시간 간격 캣멀-롬(`timeline.spline_at`, `evaluate.splineAt`), 처음 · 끝만 천천히. 피사계 심도: 화면 높이 2.5 % 조리개 |
| 6 애니메이션 | 공이 커지는 성장(논문과 다름) | 모델링 | 자라나기 키 = 구 ∩ 최종 모양(Boolean), 금 녹이기 = 줄어드는 구 → 둥근 씨앗 |
| 7 Cycles | 표본 24 · 잡음 제거 없음 · CPU | 설정 + GPU | 프로필별 적응 표본 기준 미리 보기 0.03 / 직접 0.01 / 최종 0.005, light tree, persistent data, OIDN(RGB+알베도+법선, ACCURATE) |
| 8 AI 영상 | 이 시스템에 AI 영상 생성은 아직 연결되지 않음(5단계 계획) — 점검할 결과가 없음 | — | — |
| 9 해상도 · 인코딩 | 최종도 CRF 18 medium | 설정 | 최종: 3840×2160, H.264 high, preset slow, CRF 14, tune film, yuv420p, +faststart |

GPU 와 설정의 구분: 잡음 · 렌더 시간은 GPU 문제(이 노트북 CPU 960×540 · 48 표본 = 266 초/장). 검은 금 · 불투명 유리 · 흰 덩어리 · 네온 · 멈칫하는 카메라 · 모양 차이는 설정 · 코드 문제라 고쳤다.

미리 보기와 최종의 분리(렌더 창 '품질'):
- 미리 보기: 이 컴퓨터, Cycles, 640×360, 표본 24, 초당 12 장, OIDN 잡음 제거, 화면에 PREVIEW(논문용 아님 — 그래서 제출처 확인 없이 잡음 제거 허용).
- 최종 4K: 클라우드 GPU 꾸러미, 3840×2160, 표본 1024(잡음 0.005 에서 멈춤), 헬리코이드 격자 160, CRF 14. 잡음 제거는 제출처가 허용할 때만.
- 장면별 다시 렌더: 렌더 창 '시작(초)' + '길이'로 그 장면만. 클라우드 작업은 --start/--end 와 이미 그린 프레임 건너뛰기.
