from __future__ import annotations

import asyncio
import hashlib
import io
import json
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Header, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen import canvas

from .engine import DATA, build_research_graph
from .storage import DatabaseStore


class CreateRunRequest(BaseModel):
    company_ids: list[str] = Field(min_length=1, max_length=3)
    question: str = Field(min_length=8, max_length=500)
    period_start: int = Field(default=2024, ge=2022, le=2024)
    period_end: int = Field(default=2024, ge=2022, le=2024)
    as_of: date = Field(default=date(2025, 6, 30))


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


async def _worker(queue: asyncio.Queue[str], graph: Any, store: DatabaseStore) -> None:
    while True:
        run_id = await queue.get()
        run = store.get_run(run_id)
        if run is None:
            queue.task_done()
            continue
        store.update_run(
            run_id,
            status="running",
            stage="대기열에서 실행 시작",
            progress=5,
            message="분석을 시작했습니다.",
        )

        async def update_progress(stage: str, progress: int, message: str) -> None:
            store.update_run(run_id, stage=stage, progress=progress, message=message)

        try:
            result = await graph.ainvoke(
                {
                    "request": run["request"],
                    "report_id": run["report_id"],
                    "progress_callback": update_progress,
                }
            )
            report = result["report"]
            store.save_report(run_id, report)
        except Exception as exc:  # the run API returns a stable failure state to the demo UI
            store.update_run(
                run_id,
                status="failed",
                stage="실패",
                progress=100,
                error=f"분석 실행 중 오류가 발생했습니다: {type(exc).__name__}",
                message="분석 중 오류가 발생했습니다.",
            )
        finally:
            queue.task_done()


@asynccontextmanager
async def lifespan(app: FastAPI):
    store = DatabaseStore()
    store.initialize()
    data = store.seed_and_load(DATA)
    graph = build_research_graph(data)
    queue: asyncio.Queue[str] = asyncio.Queue()
    app.state.store = store
    app.state.data = data
    app.state.graph = graph
    app.state.queue = queue
    for run_id in store.recover_runs():
        queue.put_nowait(run_id)
    worker_task = asyncio.create_task(_worker(queue, graph, store))
    yield
    worker_task.cancel()
    try:
        await worker_task
    except asyncio.CancelledError:
        pass
    store.dispose()


app = FastAPI(
    title="AI 기업 리서치 POC",
    description="고정 공개 자료로 실행되는 기업 비교 리서치 시연 API",
    version="0.1.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {
        "status": "ok",
        "mode": "normalized-demo-corpus",
        "storage": app.state.store.backend_name,
    }


@app.get("/api/companies")
async def companies() -> list[dict[str, Any]]:
    return app.state.data["companies"]


@app.post("/api/runs", status_code=202)
async def create_run(
    payload: CreateRunRequest,
    response: Response,
    idempotency_key: str = Header(alias="Idempotency-Key", min_length=8, max_length=120),
) -> dict[str, Any]:
    if payload.period_end < payload.period_start:
        raise HTTPException(status_code=422, detail="period_end는 period_start보다 빠를 수 없습니다.")
    if len(set(payload.company_ids)) != len(payload.company_ids):
        raise HTTPException(status_code=422, detail="같은 기업을 중복 선택할 수 없습니다.")
    known_ids = {company["id"] for company in app.state.data["companies"]}
    unknown_ids = sorted(set(payload.company_ids) - known_ids)
    if unknown_ids:
        raise HTTPException(status_code=422, detail=f"알 수 없는 기업 ID: {', '.join(unknown_ids)}")

    normalized = payload.model_dump(mode="json")
    request_hash = hashlib.sha256(
        json.dumps(normalized, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    idempotency_scope = f"demo-team:{idempotency_key}"
    run_id = str(uuid4())
    report_id = str(uuid4())
    run = {
        "id": run_id,
        "report_id": report_id,
        "status": "queued",
        "stage": "실행 대기",
        "progress": 0,
        "message": "요청을 작업 큐에 등록했습니다.",
        "created_at": _now(),
        "updated_at": _now(),
        "request": normalized,
        "missing_items": [],
    }
    try:
        saved_run, replay = app.state.store.create_run(
            run,
            request_hash=request_hash,
            request_key=idempotency_scope,
        )
    except ValueError as exc:
        if str(exc) == "idempotency_conflict":
            raise HTTPException(status_code=409, detail="같은 요청 키에 다른 입력이 전달됐습니다.") from exc
        raise
    if replay:
        response.headers["Idempotent-Replay"] = "true"
        return saved_run
    await app.state.queue.put(saved_run["id"])
    return saved_run


@app.get("/api/runs/{run_id}")
async def get_run(run_id: str) -> dict[str, Any]:
    run = app.state.store.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="실행을 찾을 수 없습니다.")
    return run


@app.get("/api/reports/{report_id}")
async def get_report(report_id: str) -> dict[str, Any]:
    report = app.state.store.get_report(report_id)
    if report is None:
        raise HTTPException(status_code=404, detail="리포트를 아직 찾을 수 없습니다.")
    return report


def _wrap_cjk(text: str, font_name: str, font_size: float, max_width: float) -> list[str]:
    lines: list[str] = []
    current = ""
    for character in text:
        if character == "\n":
            lines.append(current)
            current = ""
            continue
        candidate = current + character
        if current and pdfmetrics.stringWidth(candidate, font_name, font_size) > max_width:
            lines.append(current)
            current = character
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines or [""]


def _make_pdf(report: dict[str, Any]) -> bytes:
    buffer = io.BytesIO()
    font_name = "HYSMyeongJo-Medium"
    try:
        pdfmetrics.registerFont(UnicodeCIDFont(font_name))
    except Exception:
        pass

    page_width, page_height = A4
    margin = 44
    content_width = page_width - margin * 2
    pdf = canvas.Canvas(buffer, pagesize=A4)
    y = page_height - 48

    def new_page() -> None:
        nonlocal y
        pdf.showPage()
        y = page_height - 48

    def draw_line(text: str, size: float = 10, color: str = "#27364B", gap: float = 16) -> None:
        nonlocal y
        lines = _wrap_cjk(text, font_name, size, content_width)
        if y - len(lines) * gap < 54:
            new_page()
        pdf.setFont(font_name, size)
        pdf.setFillColor(HexColor(color))
        for line in lines:
            pdf.drawString(margin, y, line)
            y -= gap

    def section(title: str) -> None:
        nonlocal y
        y -= 7
        draw_line(title, 13, "#173C66", 20)
        y -= 2

    request = report["request"]
    company_names = ", ".join(company["name"] for company in report["companies"])
    draw_line("AI 기업 리서치 비교 리포트", 20, "#132B45", 26)
    draw_line(
        f"기업: {company_names}  |  분석 기간: FY{request['period_start']}–FY{request['period_end']}  |  기준일: {request['as_of']}",
        9,
        "#65748A",
        15,
    )
    draw_line(f"질문: {request['question']}", 10, "#27364B", 18)
    draw_line(f"생성일: {report['generated_at']}  |  상태: {report['status']}", 9, "#65748A", 15)

    section("요약")
    for item in report["summary"]:
        refs = "  [" + ", ".join(item["source_ids"]) + "]" if item["source_ids"] else ""
        draw_line("• " + item["text"] + refs, 10, "#27364B", 17)

    section("재무 비교")
    if not report["metrics"]:
        draw_line("기준일에 이용할 수 있는 재무 자료가 없습니다.", 10)
    for row in report["metrics"]:
        draw_line(
            f"FY{row['year']} {row['company_name']} ({row['stock_code']})  "
            f"매출 {_format_number(row['revenue_krw'])}원  |  "
            f"영업이익 {_format_number(row['operating_profit_krw'])}원  |  "
            f"영업이익률 {row['operating_margin_percent']:.1f}%  "
            f"[{row['source_id']}]",
            9,
            "#27364B",
            15,
        )

    section("AI·제품 발표")
    for event in report["events"]:
        draw_line(f"{event['date']}  {event['company_name']} · {event['title']}", 10, "#27364B", 16)
        draw_line(f"{event['summary']}  [{', '.join(event['source_ids'])}]", 9, "#65748A", 15)
    if not report["events"]:
        draw_line("선택 기간과 기준일에 해당하는 발표 자료가 없습니다.", 10)

    section("검증·확인 항목")
    for item in report["validations"]:
        draw_line(f"{item['status']} · {item['label']}: {item['detail']}", 9, "#27364B", 15)
    for item in report["missing_items"]:
        draw_line(f"자료 누락: {item}", 9, "#9B4E15", 15)

    section("근거 문서")
    for source in report["sources"]:
        draw_line(
            f"[{source['id']}] {source['title']} · {source['source_type']} · 공개일 {source['published_at']} · {source['location']}",
            9,
            "#27364B",
            15,
        )
        draw_line(source["url"], 7, "#4A6F9B", 12)

    y -= 7
    draw_line(report["data_notice"], 8, "#65748A", 13)
    pdf.save()
    return buffer.getvalue()


def _format_number(value: int) -> str:
    return f"{value:,}"


@app.get("/api/reports/{report_id}/pdf")
async def download_report_pdf(report_id: str) -> StreamingResponse:
    report = app.state.store.get_report(report_id)
    if report is None:
        raise HTTPException(status_code=404, detail="리포트를 찾을 수 없습니다.")
    pdf_bytes = _make_pdf(report)
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="company-research-{report_id}.pdf"'},
    )
