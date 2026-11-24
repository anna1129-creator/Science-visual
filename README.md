# SCIENCE VISUAL STUDIO

실제 과학 데이터(CSV · VTK 계열)를 검증하고 3D로 보여 주는 웹 플랫폼입니다.
가장 중요한 원칙은 **과학적 정확성**입니다. 보기 좋게 하려고 값을 바꾸거나, 계산하지 않은 결과를 만들어 보여 주지 않습니다.

지금은 **Phase 1**(대시보드 · 프로젝트 관리 · CSV / VTK 업로드 · 데이터 검증 · 기본 3D 뷰포트 · 물체 선택과 편집)까지 구현했습니다.
테스트 결과와 구현한 기능, 아직 없는 기능, 알려진 제한은 [docs/PHASE1.md](docs/PHASE1.md)에 정리했습니다.

화면 언어는 영어(기본) · 한국어 · 중국어(간체) · 일본어 중에서 고를 수 있습니다. 메뉴와 안내 글만 번역하고, 데이터 값 · 변수 이름 · 단위는 번역하지 않습니다.

## 구성

| 부분 | 기술 |
|---|---|
| 화면 | Next.js 16 · React 19 · TypeScript · Tailwind CSS 4 · Three.js · React Three Fiber · Drei · zustand |
| 서버 | Python 3.11 · FastAPI · SQLAlchemy(async) |
| 과학 계산 | NumPy · VTK 9.5 · PyVista |
| 데이터베이스 | 개발: SQLite / 운영: PostgreSQL(`DATABASE_URL`만 바꾸면 됨) |
| 오래 걸리는 작업 | 서버 안 작업 실행기(Celery로 바꿀 수 있게 나눔) |
| 파일 저장 | 로컬 폴더(S3 호환 저장소로 바꿀 수 있게 나눔) |

```
backend/app/
  projects/   프로젝트 · 장면 구조 검사 · 버전 · 복제 · 내보내기/가져오기(.svs.zip)
  datasets/   업로드 · 검증 6단계 · 단위 · 표시용 파생 데이터 · 이력 · 견본 데이터
  jobs/       작업 실행기 · 진행률 · 취소
  storage/    원본(읽기 전용, sha256 이름) · 파생 파일
  system/     상태 · 지원 형식(실제로 되는 것만 implemented)
frontend/src/
  features/editor/   3D 편집기(계층 · 뷰포트 · 속성 · 데이터 · 작업 · 버전)
  features/...       대시보드 · 프로젝트 라이브러리 · 설정 · 메뉴
  i18n/              en · ko · zh-CN · ja
```

## 실행 (Windows 기준)

Docker 없이 바로 실행됩니다. Python 3.11이 필요합니다(VTK · asyncpg 휠 때문).

```powershell
# 서버
cd backend
py -3.11 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000

# 화면 (다른 창)
cd frontend
npm install
npm run dev
```

브라우저에서 http://localhost:3000 을 엽니다. 서버 주소를 바꾸려면 `frontend/.env.local`에 `NEXT_PUBLIC_API_URL`을 적습니다.
서버 설정(데이터베이스 · 저장 폴더 · 업로드 한도 · 표시 한도)은 [backend/.env.example](backend/.env.example)에 있는 환경변수로 바꿉니다.

로그인이 없는 단일 사용자용이라 서버는 `127.0.0.1`에서만 켭니다.

## 테스트

```powershell
cd backend;  .\.venv\Scripts\python -m pytest -q
cd frontend; npm test; npx tsc --noEmit; npm run build
```

`TEST_DATABASE_URL`을 지정하면 서버 테스트를 PostgreSQL에서도 돌릴 수 있습니다.

## 과학적 정확성 규칙을 코드에서 지킨 방법

| 문서 규칙 | 구현 |
|---|---|
| 원본 데이터 보존 | 원본은 sha256 이름의 **읽기 전용** 파일로 둡니다. 화면용 데이터는 따로 만듭니다. 내보낸 프로젝트를 가져올 때 해시가 다르면 거부합니다. |
| 단위와 좌표계 기록 | CSV 머리글 `pressure [Pa]`에서만 단위를 읽고, 짐작하지 않습니다. 단위가 없으면 경고하고, 사용자가 지정하면 "직접 지정"으로 기록합니다(값은 바꾸지 않음). |
| 데이터 변환 이력 | 올림 · 검증 · 표시 파생 · 단위 변경 · 열 선택 · 복제 · 가져오기를 데이터마다 이력으로 남깁니다. |
| 시각화 설정과 계산 파라미터 분리 | 색 지도 · 범위 · 위치는 장면(scene)에만, 데이터 통계는 원본 정밀도(float64)로 메타데이터에 따로 둡니다. 화면 이동은 데이터 좌표를 바꾸지 않습니다. |
| 완료되지 않은 계산을 완료처럼 표시하지 않음 | 진행률은 실제 검증 단계 수(6단계 중 몇 단계)입니다. 서버가 처리 중에 꺼지면 다시 켤 때 "서버 재시작"으로 실패 처리합니다. |
| 계산 방법 기록 | 표시용 파생 방법(겉면 추출 · 삼각형 분할 · float32 · 표본 간격)과 크기(magnitude) 계산식을 응답과 이력에 남깁니다. |
| 데이터가 부족하면 알림 | 좌표 없는 행 · NaN · 무한대 · 글자 값 · 줄 길이가 다른 행을 세어 경고합니다. 빼는 행은 몇 줄인지 보여 줍니다. |
| 지원하지 않는 기능을 구현된 것처럼 표시하지 않음 | 서버 `/capabilities`가 실제로 되는 형식 · 기능만 `implemented`로 알려 줍니다. 아직 없는 메뉴는 눌리지 않고 Phase 번호를 붙입니다. |
| 더미 데이터와 실제 데이터 구분 | 견본 데이터는 수식과 함께 "견본" 표시를 붙입니다. |

## 만들면서 찾은 문제

- **잘린 legacy `.vtk` 파일이 오류 없이 쓰레기 값을 돌려줌**: pyvista는 경고만 내고 1e-38 같은 빈 메모리 값을 점 좌표로 돌려줬습니다. VTK 출력창 글을 직접 받아 "Error reading" 경고를 실패로 처리합니다(`vtk_reader.read_mesh`).
- **`vtkTriangleFilter`가 `PassLinesOff`인데도 2점 선을 남기고 그 셀 값에 빈 메모리 값(1.26e-311)을 넣음**: 선이 섞인 파일에서 색이 틀리게 나올 수 있어, 필터에 넣기 전에 면(polys · strips)만 직접 골라냅니다(`vtk_reader.faces_only`).
- **온도 열 `T`를 시간 열로 오인**: 첫 시각만 보여 주는 규칙 때문에 점 4개 중 1개만 보였습니다. 한 글자 이름은 소문자 `t`만 시간으로 보고, 열 고르기에서 시간 열을 직접 고르거나 끌 수 있게 했습니다.
- **원본을 확장자 없이 저장해서 pyvista가 다른 라이브러리(meshio)로 넘어감**: 형식을 명시해 읽습니다(`force_ext`).
- **큰 좌표(UTM 등)를 float32로 옮기면 정밀도 손실**: 범위 가운데를 원점으로 빼고 옮긴 뒤 화면에서 다시 더합니다. 4,500,000 m 근처 좌표에서 오차가 1 mm 미만인 것을 테스트로 확인합니다.
