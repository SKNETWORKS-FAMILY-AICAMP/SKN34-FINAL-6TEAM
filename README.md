# AI 기업 리서치 POC

공개 자료에서 기업 재무와 AI·제품 발표를 찾아 출처와 함께 비교하는 6팀 기획서 기반 POC입니다.

## 실행 방법

### 1. 백엔드 실행

Python 3.10 이상을 준비한 뒤 저장소 루트에서 실행합니다.

~~~sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
uvicorn app.main:app --reload --app-dir backend --port 8000
~~~

API 문서는 http://localhost:8000/docs 에서 확인할 수 있습니다.

### 2. 프론트엔드 실행

다른 터미널에서 실행합니다.

~~~sh
cd frontend
npm install
npm run dev
~~~

Node.js 18 이상으로 설치한 뒤 브라우저에서 http://localhost:5173 을 엽니다. 다른 API 주소를 쓸 때는 frontend/.env에 VITE_API_URL=http://localhost:8000을 설정할 수 있습니다.

## 들어 있는 흐름

- 기업 선택: NAVER(035420), 카카오(035720), 솔트룩스(304100), 한 번에 최대 3개
- 기간·기준일 선택: FY2022~FY2024 재무와 AI·제품 발표 자료
- 비동기 분석 요청: POST /api/runs가 실행 ID를 반환하고, GET /api/runs/{run_id}에서 상태와 단계를 조회
- LangGraph 처리 흐름: 기업 식별 → 공개 문서 검색 → 재무 데이터 조회 → 범위·통화·계산값 검증 → 근거 연결 리포트 작성
- 근거 탐색: 화면의 S번호를 누르면 원문 문서로 이동
- PDF 저장: 화면과 같은 리포트 데이터로 PDF를 생성
- 요청 중복 방지: Idempotency-Key가 같은 입력에는 기존 실행을 돌려주고, 입력이 다르면 409를 반환
- 출처 공개일보다 기준일이 빠른 자료는 제외하고 누락 사유를 표시

## 시연 데이터와 출처

백엔드는 backend/data/demo.json의 고정 자료를 사용합니다. 예시 재무 값은 공개된 회사 자료에서 가져왔으며, 리포트에는 문서 ID·공개일·위치를 표시합니다.

| ID | 내용 |
| --- | --- |
| S07, S21 | NAVER FY2022~FY2024 재무 및 2024년 실적 발표·통합보고서 |
| S08, S18, S19, S20 | 카카오 연간 실적 발표 및 연결 재무제표 |
| S09 | 카카오 FY2024 ESG 재무 요약 |
| S10 | NAVER HyperCLOVA X HCX-DASH 발표 |
| S11 | 카카오 Kanana 발표 |
| S17 | 솔트룩스 제44기 사업보고서 |
| S22, S23 | 솔트룩스 LUXIA-ON 및 LUXIA 2 발표 |

카카오 FY2024 영업이익은 문서별로 4,915억 원(S08), 4,952.78억 원(S18), 4,602억 원(S09)으로 다르게 기재돼 있습니다. 비교표에는 연결 재무제표(S18)를 표시하고 차이를 별도 확인 항목으로 남깁니다. 문서 유형과 공개일이 다른 값을 하나로 합치지 않습니다.

## 구현 범위와 제한

- 검색은 시연 코퍼스에 대한 한국어 키워드·동의어 검색입니다. 벡터 검색, 외부 LLM 생성, 실시간 DART·뉴스·IR API 수집은 연결하지 않았습니다.
- 숫자와 영업이익률은 고정된 정형 자료에서 조회·계산합니다. 요약 문장은 해당 값과 발표 자료를 조합하는 규칙 기반입니다.
- 큐, 실행 상태, 리포트는 프로세스 메모리에만 저장됩니다. 서버를 다시 시작하면 초기화됩니다. RabbitMQ, PostgreSQL, 권한·팀 소유권 검사는 아직 연결하지 않았습니다.
- 이 앱은 UI와 흐름 검증용 POC입니다. 재무 수치와 공개일은 실제 사용 전에 원문에서 다시 확인해야 합니다.

## API

| 메서드 | 경로 | 역할 |
| --- | --- | --- |
| GET | /api/health | 실행 상태 |
| GET | /api/companies | 시연 기업 목록 |
| POST | /api/runs | 분석 요청 등록 |
| GET | /api/runs/{run_id} | 실행 상태 조회 |
| GET | /api/reports/{report_id} | 생성된 리포트 조회 |
| GET | /api/reports/{report_id}/pdf | PDF 다운로드 |
