from __future__ import annotations

import asyncio
import json
import re
from datetime import date
from pathlib import Path
from typing import Any, Awaitable, Callable, TypedDict

from langgraph.graph import END, START, StateGraph


DATA_PATH = Path(__file__).resolve().parents[1] / "data" / "demo.json"
DATA: dict[str, Any] = json.loads(DATA_PATH.read_text(encoding="utf-8"))
ProgressCallback = Callable[[str, int, str], Awaitable[None]]


class ResearchState(TypedDict, total=False):
    request: dict[str, Any]
    report_id: str
    progress_callback: ProgressCallback
    companies: list[dict[str, Any]]
    metrics: list[dict[str, Any]]
    events: list[dict[str, Any]]
    sources: list[dict[str, Any]]
    missing_items: list[str]
    validations: list[dict[str, Any]]
    retrieval: dict[str, Any]
    report: dict[str, Any]


def _parse_day(value: str) -> date:
    return date.fromisoformat(value)


def _tokenize(value: str) -> set[str]:
    return {part.lower() for part in re.findall(r"[가-힣]{2,}|[a-zA-Z0-9]+", value)}


def _score_document(query: str, text: str) -> int:
    query_terms = _tokenize(query)
    document = text.lower()
    score = sum(2 if term in document else 0 for term in query_terms)
    aliases = {
        "매출": ("매출액", "영업수익", "revenue"),
        "영업수익": ("매출", "매출액", "revenue"),
        "영업이익률": ("영업이익", "margin", "이익률"),
        "제품": ("서비스", "모델", "출시"),
        "ai": ("인공지능", "생성형"),
        "발표": ("공개", "출시"),
    }
    for term in query_terms:
        if term in aliases and any(alias in document for alias in aliases[term]):
            score += 1
    return score


def _company_index(corpus: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {company["id"]: company for company in corpus["companies"]}


def _source_index(corpus: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {source["id"]: source for source in corpus["sources"]}


def _financial_row(corpus: dict[str, Any], company_id: str, year: int) -> dict[str, Any] | None:
    for item in corpus["financials"]:
        if item["company_id"] == company_id and item["year"] == year:
            return item
    return None


def _available_source(corpus: dict[str, Any], source_id: str, as_of: date) -> bool:
    source = _source_index(corpus).get(source_id)
    if source is None:
        return False
    published_at = source.get("published_at")
    return published_at is None or _parse_day(published_at) <= as_of


def _format_trillion(value: int) -> str:
    return f"{value / 1_000_000_000_000:.2f}조 원"


async def _notify(state: ResearchState, stage: str, progress: int, message: str) -> None:
    callback = state.get("progress_callback")
    if callback is not None:
        await callback(stage, progress, message)
    await asyncio.sleep(0.15)


def build_research_graph(corpus: dict[str, Any] | None = None) -> Any:
    corpus = corpus or DATA

    async def resolve_companies(state: ResearchState) -> dict[str, Any]:
        await _notify(state, "기업 식별", 15, "종목코드와 분석 범위를 확인하고 있습니다.")
        selected = set(state["request"]["company_ids"])
        companies = [company for company in corpus["companies"] if company["id"] in selected]
        return {"companies": companies}

    async def retrieve_evidence(state: ResearchState) -> dict[str, Any]:
        await _notify(state, "근거 검색", 42, "고정 시연 자료에서 질문과 기간에 맞는 출처를 찾고 있습니다.")
        request = state["request"]
        selected = set(request["company_ids"])
        start_year = request["period_start"]
        end_year = request["period_end"]
        as_of = _parse_day(request["as_of"])
        query = request["question"]

        candidate_sources = [
            source
            for source in corpus["sources"]
            if (source["company_id"] is None or source["company_id"] in selected)
            and _available_source(corpus, source["id"], as_of)
        ]
        ranked = sorted(
            candidate_sources,
            key=lambda source: (
                _score_document(query, source.get("search_text", "")),
                source["published_at"],
            ),
            reverse=True,
        )
        chosen_ids: list[str] = []
        for source in ranked[:8]:
            chosen_ids.append(source["id"])

        for company_id in selected:
            for year in range(start_year, end_year + 1):
                row = _financial_row(corpus, company_id, year)
                if row and _available_source(corpus, row["source_id"], as_of):
                    chosen_ids.append(row["source_id"])
        for event in corpus["events"]:
            event_day = _parse_day(event["date"])
            if (
                event["company_id"] in selected
                and start_year <= event_day.year <= end_year
                and event_day <= as_of
                and all(_available_source(corpus, source_id, as_of) for source_id in event["source_ids"])
            ):
                chosen_ids.extend(event["source_ids"])
        for discrepancy in corpus["discrepancies"]:
            if (
                discrepancy["company_id"] in selected
                and start_year <= discrepancy["year"] <= end_year
                and all(_available_source(corpus, item, as_of) for item in discrepancy["source_ids"])
            ):
                chosen_ids.extend(discrepancy["source_ids"])

        source_index = _source_index(corpus)
        unique_ids = list(dict.fromkeys(chosen_ids))
        evidence = [source_index[item] for item in unique_ids if item in source_index]
        return {
            "sources": evidence,
            "retrieval": {
                "method": "한국어 키워드·동의어 기반 고정 코퍼스 검색",
                "candidate_count": len(candidate_sources),
                "retrieved_count": len(evidence),
                "query": query,
            },
        }

    async def query_financial_data(state: ResearchState) -> dict[str, Any]:
        await _notify(state, "재무 조회", 64, "연결 기준과 원화 단위를 확인해 재무 값을 불러옵니다.")
        request = state["request"]
        as_of = _parse_day(request["as_of"])
        rows: list[dict[str, Any]] = []
        missing: list[str] = []
        companies = _company_index(corpus)
        for company_id in request["company_ids"]:
            for year in range(request["period_start"], request["period_end"] + 1):
                row = _financial_row(corpus, company_id, year)
                label = f"{companies[company_id]['name']} FY{year}"
                if row is None:
                    missing.append(f"{label}: 시연 재무 자료가 없습니다.")
                    continue
                if not _available_source(corpus, row["source_id"], as_of):
                    missing.append(
                        f"{label}: 근거 문서 {row['source_id']}가 기준일({as_of.isoformat()}) 이후 공개됐습니다."
                    )
                    continue
                if row["revenue_krw"] == 0:
                    missing.append(f"{label}: 영업이익률을 계산할 매출 분모가 0입니다.")
                    continue
                rows.append(
                    {
                        **row,
                        "revenue_trillion": round(row["revenue_krw"] / 1_000_000_000_000, 4),
                        "operating_profit_trillion": round(
                            row["operating_profit_krw"] / 1_000_000_000_000, 4
                        ),
                        "operating_margin_percent": round(
                            row["operating_profit_krw"] / row["revenue_krw"] * 100, 1
                        ),
                        "company_name": companies[company_id]["name"],
                        "stock_code": companies[company_id]["stock_code"],
                    }
                )
        return {"metrics": rows, "missing_items": missing}

    async def validate_report_basis(state: ResearchState) -> dict[str, Any]:
        await _notify(state, "근거·수치 검증", 82, "기간·연결 범위·통화와 문서 간 수치 차이를 확인합니다.")
        metrics = state.get("metrics", [])
        validations: list[dict[str, Any]] = [
            {
                "id": "period",
                "label": "회계 기간",
                "status": "통과",
                "detail": "각 재무 값은 선택한 FY 기간과 일치합니다.",
            },
            {
                "id": "scope",
                "label": "재무 범위",
                "status": "통과" if len({row["scope"] for row in metrics}) <= 1 else "확인 필요",
                "detail": "비교 행의 연결·별도 범위를 확인했습니다.",
            },
            {
                "id": "currency",
                "label": "통화·단위",
                "status": "통과" if len({row["currency"] for row in metrics}) <= 1 else "확인 필요",
                "detail": "원화(KRW) 기준이며 계산 전 원 단위로 정규화했습니다.",
            },
            {
                "id": "margin",
                "label": "영업이익률",
                "status": "통과",
                "detail": "영업이익 ÷ 매출 × 100으로 코드에서 계산했습니다.",
            },
        ]

        request = state["request"]
        as_of = _parse_day(request["as_of"])
        discrepancies = []
        for item in corpus["discrepancies"]:
            if (
                item["company_id"] in request["company_ids"]
                and request["period_start"] <= item["year"] <= request["period_end"]
                and all(_available_source(corpus, source_id, as_of) for source_id in item["source_ids"])
            ):
                discrepancies.append(item)
                validations.append(
                    {
                        "id": item["id"],
                        "label": "카카오 FY2024 영업이익 출처 간 차이",
                        "status": "확인 필요",
                        "detail": item["message"],
                    }
                )

        return {"validations": validations, "discrepancies": discrepancies}

    async def prepare_report(state: ResearchState) -> dict[str, Any]:
        await _notify(state, "리포트 작성", 94, "문장과 표에 근거 ID를 연결하고 있습니다.")
        request = state["request"]
        as_of = _parse_day(request["as_of"])
        start_year = request["period_start"]
        end_year = request["period_end"]
        companies = state.get("companies", [])
        metrics = state.get("metrics", [])
        sources = state.get("sources", [])
        events = []
        for item in corpus["events"]:
            event_date = _parse_day(item["date"])
            if (
                item["company_id"] in request["company_ids"]
                and start_year <= event_date.year <= end_year
                and event_date <= as_of
                and all(_available_source(corpus, source_id, as_of) for source_id in item["source_ids"])
            ):
                events.append(
                    {
                        **item,
                        "company_name": _company_index(corpus)[item["company_id"]]["name"],
                    }
                )

        summary: list[dict[str, Any]] = []
        latest_year = end_year
        latest_rows = [row for row in metrics if row["year"] == latest_year]
        if latest_rows:
            best_margin = max(latest_rows, key=lambda row: row["operating_margin_percent"])
            best_revenue = max(latest_rows, key=lambda row: row["revenue_krw"])
            margin_source_ids = list(dict.fromkeys(row["source_id"] for row in latest_rows))
            summary.append(
                {
                    "text": (
                        f"FY{latest_year} 연결 기준 영업이익률은 {best_margin['company_name']}가 "
                        f"{best_margin['operating_margin_percent']:.1f}%로 선택 기업 중 가장 높습니다. "
                        "영업이익률은 영업이익을 매출로 나눠 계산했습니다."
                    ),
                    "source_ids": margin_source_ids,
                    "kind": "comparison",
                }
            )
            summary.append(
                {
                    "text": (
                        f"FY{latest_year} 연결 매출은 {best_revenue['company_name']}가 "
                        f"{_format_trillion(best_revenue['revenue_krw'])}로 가장 큽니다."
                    ),
                    "source_ids": [best_revenue["source_id"]],
                    "kind": "financial",
                }
            )
        else:
            summary.append(
                {
                    "text": f"FY{latest_year} 재무 값은 기준일과 출처 공개일을 확인한 뒤 비교해야 합니다.",
                    "source_ids": [],
                    "kind": "notice",
                }
            )

        if events:
            first_event = events[0]
            summary.append(
                {
                    "text": (
                        f"선택 기간에 {len(events)}건의 회사 AI·제품 발표가 확인됩니다. "
                        f"예: {first_event['company_name']}의 {first_event['title']}."
                    ),
                    "source_ids": list(
                        dict.fromkeys(source_id for event in events for source_id in event["source_ids"])
                    ),
                    "kind": "event",
                }
            )
        else:
            summary.append(
                {
                    "text": "선택한 기간과 기준일 안에서 확인된 AI·제품 발표 자료가 없습니다.",
                    "source_ids": [],
                    "kind": "notice",
                }
            )

        source_ids = list(dict.fromkeys(
            [row["source_id"] for row in metrics]
            + [source_id for event in events for source_id in event["source_ids"]]
            + [source_id for item in state.get("discrepancies", []) for source_id in item["source_ids"]]
            + [source["id"] for source in sources]
        ))
        source_index = _source_index(corpus)
        report_sources = [source_index[source_id] for source_id in source_ids if source_id in source_index]

        report = {
            "id": state["report_id"],
            "generated_at": date.today().isoformat(),
            "request": request,
            "companies": companies,
            "summary": summary,
            "metrics": metrics,
            "events": events,
            "validations": state.get("validations", []),
            "discrepancies": state.get("discrepancies", []),
            "missing_items": state.get("missing_items", []),
            "sources": report_sources,
            "retrieval": state.get("retrieval", {}),
            "data_notice": "공식 공개 자료를 확인해 만든 고정 시연 데이터입니다. 실시간 수집이나 투자 판단을 위한 최신 데이터가 아닙니다.",
        }
        report["status"] = "partial" if report["missing_items"] else "completed"
        return {"events": events, "report": report}

    graph = StateGraph(ResearchState)
    graph.add_node("resolve_companies", resolve_companies)
    graph.add_node("retrieve_evidence", retrieve_evidence)
    graph.add_node("query_financial_data", query_financial_data)
    graph.add_node("validate_report_basis", validate_report_basis)
    graph.add_node("prepare_report", prepare_report)
    graph.add_edge(START, "resolve_companies")
    graph.add_edge("resolve_companies", "retrieve_evidence")
    graph.add_edge("retrieve_evidence", "query_financial_data")
    graph.add_edge("query_financial_data", "validate_report_basis")
    graph.add_edge("validate_report_basis", "prepare_report")
    graph.add_edge("prepare_report", END)
    return graph.compile()
