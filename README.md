# AI 기업 리서치 POC

공개 자료에서 기업 재무와 AI·제품 발표를 찾아 출처와 함께 비교하는 6팀 프로젝트 POC입니다. 데이터 전처리 결과서와 데이터베이스 저장소 설계서를 바탕으로 출처 버전, 원본·표준 재무값, 기준일, 분석 실행, 리포트 근거를 관계형 저장소에 연결했습니다.

## 실행 방법

### 백엔드

Python 3.10 이상에서 저장소 루트 기준으로 실행합니다.

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
uvicorn app.main:app --reload --app-dir backend --port 8000
```

`DATABASE_URL`을 생략하면 `backend/data/ai_research_poc.db`에 SQLite 데이터베이스를 만듭니다. PostgreSQL을 사용할 때는 서버와 데이터베이스를 준비한 뒤 실행 전에 연결 문자열을 설정합니다.

```sh
export DATABASE_URL='postgresql+psycopg://사용자:비밀번호@localhost:5432/ai_research'
uvicorn app.main:app --reload --app-dir backend --port 8000
```

앱이 시작될 때 POC 테이블을 만들고 `backend/data/demo.json`을 기업·문서·문서 버전·재무 사실·이벤트·차이 사례 테이블에 멱등 적재합니다. 재무 사실은 출처별로 저장하며 원본 표시값·단위와 KRW 표준값을 분리합니다. 문서 원문 파일은 저장하지 않고 시연 코퍼스에 포함된 발췌문과 메타데이터만 사용합니다. API 문서는 http://localhost:8000/docs 에서 확인할 수 있습니다.

### 프론트엔드

다른 터미널에서 Node.js 18 이상으로 실행합니다.

```sh
cd frontend
npm install
npm run dev
```

브라우저에서 http://localhost:5173 을 엽니다. API 주소를 변경하려면 `frontend/.env`에 `VITE_API_URL=http://localhost:8000`을 설정합니다.

## POC 데이터

시연 코퍼스는 NAVER, 카카오, 솔트룩스 3개사와 출처 12건, 회사·연도별 재무 묶음 9건, 기술·제품 이벤트 4건으로 구성됩니다. 이 수치는 전체 자료 적재량이 아닌 고정 시연 자료의 규모입니다.

| 출처 ID | 자료 |
| --- | --- |
| S07, S21 | NAVER 연간 실적 발표, 통합보고서 재무제표 |
| S08, S18, S19, S20 | 카카오 연간 실적 발표와 FY2022~FY2024 연결 재무자료 |
| S09 | 카카오 ESG 보고서 |
| S10 | NAVER HyperCLOVA X HCX-DASH 발표 |
| S11 | 카카오 Kanana 발표 |
| S17 | 솔트룩스 제44기 사업보고서 |
| S22, S23 | 솔트룩스 LUXIA-ON 및 LUXIA 2 발표 |

카카오 FY2024 영업이익은 다음처럼 별도 재무 사실로 저장합니다.

| 출처 | 공개일 | 원문 표시값 | 표준값 |
| --- | --- | ---: | ---: |
| S08 연간 실적 발표 | 2025-02-13 | 4,915억 원 | 491,500,000,000 KRW |
| S18 연결 재무제표 | 2025-03-18 | 495,278백만 원 | 495,278,000,000 KRW |
| S09 ESG 보고서 | 2025-06-25 | 4,602억 원 | 460,200,000,000 KRW |

비교표는 기존 POC 기준에 따라 S18을 표시 기준으로 사용합니다. 데이터베이스의 차이 사례는 `needs_review` 상태이며 채택 사실은 지정하지 않습니다. 세 값을 덮어쓰거나 평균내지 않고, 공개일이 기준일 이후인 문서는 해당 분석에서 제외합니다.

## 저장 구조

PostgreSQL을 목표 저장소로 사용할 수 있고 로컬에서는 SQLite로 같은 테이블 구조를 실행할 수 있습니다.

| 영역 | 테이블 | 저장 내용 |
| --- | --- | --- |
| 기업·별칭 | `companies`, `company_aliases` | 내부 기업 ID, 종목코드 문자열, 이름과 별칭 |
| 출처·문서 | `source_registry`, `documents`, `document_versions`, `document_chunks` | 제공자 정책 필드, 논리 문서, 해시 버전, 검색 조각과 위치 |
| 적재 이력 | `ingestion_batches`, `ingestion_items` | 멱등 요청 키, 문서별 적재 상태 |
| 재무·차이 | `financial_facts`, `fact_discrepancies`, `discrepancy_facts` | 출처별 원본값·단위·표준 KRW 값, 검토 대상과 비교 출처 |
| 기업 이벤트 | `company_events` | 발표일, 유형, 요약, 문서 버전 |
| 분석·근거 | `research_runs`, `run_source_versions`, `reports`, `report_claims`, `evidence_refs` | 요청·기준일, 사용 버전, 결과, 주장별 출처·재무 사실 |

분석 실행, 멱등성 키, 리포트와 근거 연결은 데이터베이스에 보존됩니다. 서버가 재시작되면 대기 중인 실행은 다시 큐에 넣고, 진행 중이던 실행은 중단 상태로 표시합니다.

## 제공 흐름

- 기업 선택: NAVER(035420), 카카오(035720), 솔트룩스(304100), 최대 3개
- 기간·기준일 선택: FY2022~FY2024
- `POST /api/runs`: 분석 실행 등록, `Idempotency-Key`로 중복 요청 방지
- `GET /api/runs/{run_id}`: 저장된 실행 상태와 진행 단계 조회
- LangGraph 흐름: 기업 식별 → 공개 문서 검색 → 재무 조회 → 기준 검증 → 근거 연결 리포트
- `GET /api/reports/{report_id}`: 저장된 리포트 조회
- `GET /api/reports/{report_id}/pdf`: 리포트 PDF 다운로드
- 검색 결과는 키워드·동의어 기반이며 문서 공개일을 분석 기준일과 대조

## 구현 범위와 한계

- 현재 데이터 수집은 `demo.json` 적재로 제한됩니다. DART·뉴스·IR 실시간 API, 문서 자동 파싱, 외부 큐·별도 워커는 연결하지 않았습니다.
- 작업 큐는 프로세스 내부 `asyncio.Queue`입니다. 실행·리포트는 DB에 남지만 분산 작업 처리나 다중 워커 조정은 지원하지 않습니다.
- 테이블은 POC 시작 시 SQLAlchemy `create_all`로 생성합니다. 운영 배포 전에는 Alembic 기반 스키마 마이그레이션, 백업·복구, 계정 권한과 출처별 이용 정책 검토가 필요합니다.
- 원문 파일 저장과 PostgreSQL 전문 검색, 벡터 검색은 미구현입니다. 검색 조각은 고정 JSON에 포함된 발췌문·검색어를 이용합니다.
- 독립 평가 50문항 접근 제어와 평가 실행 파이프라인은 설계 범위이며 이 POC에 포함되지 않습니다.
- POC의 수치와 공개일은 시연용 고정 스냅샷입니다. 실제 의사결정 전 원문 자료와 최신 공시를 확인해야 합니다.

## API

| 메서드 | 경로 | 역할 |
| --- | --- | --- |
| GET | `/api/health` | API 상태와 저장소 유형 |
| GET | `/api/companies` | 저장된 기업 목록 |
| POST | `/api/runs` | 분석 실행 등록 |
| GET | `/api/runs/{run_id}` | 실행 상태 조회 |
| GET | `/api/reports/{report_id}` | 리포트 조회 |
| GET | `/api/reports/{report_id}/pdf` | 리포트 PDF 다운로드 |

													128 텍스트 # AI 기업 리서치 POC

공개 자료에서 기업 재무와 AI·제품 발표를 찾아 출처와 함께 비교하는 6팀 프로젝트 POC입니다. 데이터 전처리 결과서와 데이터베이스 저장소 설계서를 바탕으로 출처 버전, 원본·표준 재무값, 기준일, 분석 실행, 리포트 근거를 관계형 저장소에 연결했습니다.

## 실행 방법

### 백엔드

Python 3.10 이상에서 저장소 루트 기준으로 실행합니다.

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
uvicorn app.main:app --reload --app-dir backend --port 8000
```

`DATABASE_URL`을 생략하면 `backend/data/ai_research_poc.db`에 SQLite 데이터베이스를 만듭니다. PostgreSQL을 사용할 때는 서버와 데이터베이스를 준비한 뒤 실행 전에 연결 문자열을 설정합니다.
												129 목록 상자 코드 작업 표시(⌘.)
													130 텍스트 
