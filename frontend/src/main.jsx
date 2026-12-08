import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./styles.css";

const API_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";
const DEFAULT_QUESTION = "2024년 연결 매출과 영업이익률을 비교하고, AI 제품 변화를 출처와 함께 알려줘.";

function moneyInTrillion(value) {
  if (value === undefined || value === null) return "—";
  return (value / 1_000_000_000_000).toFixed(2) + "조";
}

function moneyFull(value) {
  if (value === undefined || value === null) return "자료 없음";
  return new Intl.NumberFormat("ko-KR").format(value) + "원";
}

function CitationBadges({ ids = [] }) {
  if (!ids.length) return null;
  return (
    <span className="citation-badges" aria-label="근거 문서">
      {ids.map((id) => <a key={id} className="citation-badge" href={"#source-" + id}>{id}</a>)}
    </span>
  );
}

function App() {
  const [companies, setCompanies] = useState([]);
  const [selectedIds, setSelectedIds] = useState(["naver", "kakao", "saltlux"]);
  const [periodStart, setPeriodStart] = useState(2024);
  const [periodEnd, setPeriodEnd] = useState(2024);
  const [asOf, setAsOf] = useState("2025-06-30");
  const [question, setQuestion] = useState(DEFAULT_QUESTION);
  const [run, setRun] = useState(null);
  const [report, setReport] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    fetch(API_URL + "/api/companies")
      .then((response) => {
        if (!response.ok) throw new Error("기업 목록을 불러오지 못했습니다.");
        return response.json();
      })
      .then(setCompanies)
      .catch(() => setError("API 서버에 연결할 수 없습니다. README의 실행 순서를 확인해 주세요."));
  }, []);

  const toggleCompany = (companyId) => {
    setSelectedIds((current) => {
      if (current.includes(companyId)) return current.filter((id) => id !== companyId);
      if (current.length >= 3) return current;
      return [...current, companyId];
    });
  };

  const startResearch = async (event) => {
    event.preventDefault();
    setError("");
    setReport(null);
    if (!selectedIds.length) {
      setError("분석할 기업을 하나 이상 선택해 주세요.");
      return;
    }
    if (Number(periodEnd) < Number(periodStart)) {
      setError("종료 연도는 시작 연도보다 빠를 수 없습니다.");
      return;
    }
    setBusy(true);
    setRun({ status: "queued", stage: "요청 등록", progress: 2, message: "분석 요청을 준비하고 있습니다." });
    try {
      const response = await fetch(API_URL + "/api/runs", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Idempotency-Key": crypto.randomUUID()
        },
        body: JSON.stringify({
          company_ids: selectedIds,
          question,
          period_start: Number(periodStart),
          period_end: Number(periodEnd),
          as_of: asOf
        })
      });
      const created = await response.json();
      if (!response.ok) throw new Error(created.detail || "분석 실행을 시작하지 못했습니다.");
      setRun(created);

      let latest = created;
      for (let attempt = 0; attempt < 80; attempt += 1) {
        if (["completed", "partial", "failed"].includes(latest.status)) break;
        await new Promise((resolve) => window.setTimeout(resolve, 400));
        const statusResponse = await fetch(API_URL + "/api/runs/" + created.id);
        latest = await statusResponse.json();
        setRun(latest);
      }
      if (latest.status === "failed") throw new Error(latest.error || "분석 실행에 실패했습니다.");
      if (!latest.report_id) throw new Error("분석 시간이 초과됐습니다. 다시 실행해 주세요.");
      const reportResponse = await fetch(API_URL + "/api/reports/" + latest.report_id);
      const result = await reportResponse.json();
      if (!reportResponse.ok) throw new Error(result.detail || "리포트를 불러오지 못했습니다.");
      setReport(result);
    } catch (cause) {
      setError(cause.message || "분석 실행 중 문제가 발생했습니다.");
    } finally {
      setBusy(false);
    }
  };

  const downloadPdf = () => {
    if (report) window.location.assign(API_URL + "/api/reports/" + report.id + "/pdf");
  };

  const latestYearRows = report
    ? report.metrics.filter((row) => row.year === report.request.period_end)
    : [];

  return (
    <div className="app-shell">
      <aside className="sidebar no-print">
        <div className="brand">
          <div className="brand-mark">R</div>
          <div><strong>리서치룸</strong><span>AI COMPANY INTELLIGENCE</span></div>
        </div>
        <div className="workspace-label">WORKSPACE</div>
        <div className="workspace-card">
          <div className="workspace-avatar">6</div>
          <div><strong>6팀 데모 워크스페이스</strong><small>고정 시연 자료</small></div>
          <span className="workspace-dot" />
        </div>
        <nav className="side-nav" aria-label="주 메뉴">
          <a className="active" href="#research"><span className="nav-icon">⌕</span>새 리서치</a>
          <a href="#report"><span className="nav-icon">▤</span>리포트 결과</a>
          <a href="#sources"><span className="nav-icon">↗</span>출처 라이브러리</a>
        </nav>
        <div className="sidebar-bottom">
          <div className="sidebar-note"><span className="note-icon">i</span><p>각 수치와 문장을 원문까지 따라가며 확인할 수 있습니다.</p></div>
          <div className="user-row">
            <div className="user-avatar">6</div><div><strong>6팀</strong><small>시연 사용자</small></div><span className="more">···</span>
          </div>
        </div>
      </aside>

      <main className="main-content">
        <header className="topbar no-print">
          <div className="breadcrumb">리서치 <span>/</span> 새 분석</div>
          <div className="topbar-actions">
            <span className="demo-pill"><i /> POC · 고정 자료</span>
            <button className="icon-button" type="button" aria-label="도움말">?</button>
          </div>
        </header>

        <div className="page-wrap">
          <section className="hero">
            <div>
              <div className="eyebrow"><span className="eyebrow-line" /> COMPANY RESEARCH</div>
              <h1>기업의 흐름을 읽고,<br /><em>근거까지 확인하세요.</em></h1>
              <p className="hero-copy">기업·기간·질문을 정하면 공개 자료를 모아 비교하고, 확인 가능한 출처와 함께 리포트로 정리합니다.</p>
            </div>
            <div className="hero-art" aria-hidden="true">
              <div className="orbit orbit-one" /><div className="orbit orbit-two" /><div className="art-core"><span>AI</span></div>
              <div className="art-node node-top">공시</div><div className="art-node node-left">재무</div><div className="art-node node-right">IR</div><div className="art-node node-bottom">뉴스</div>
            </div>
          </section>

          <section className="research-grid" id="research">
            <form className="research-card" onSubmit={startResearch}>
              <div className="card-heading">
                <div><div className="section-kicker">01 · 분석 조건</div><h2>무엇을 조사할까요?</h2></div>
                <span className="step-count">1 / 3</span>
              </div>

              <div className="field-block">
                <div className="field-heading"><label>분석 기업 <span className="required">*</span></label><span className="field-help">최대 3개 선택</span></div>
                <div className="company-options">
                  {companies.map((company) => {
                    const checked = selectedIds.includes(company.id);
                    const full = selectedIds.length >= 3 && !checked;
                    const logo = company.name === "NAVER" ? "N" : company.name === "카카오" ? "K" : "S";
                    return (
                      <button
                        className={"company-option" + (checked ? " selected" : "")}
                        type="button"
                        key={company.id}
                        onClick={() => toggleCompany(company.id)}
                        disabled={full}
                        aria-pressed={checked}
                      >
                        <span className={"company-logo logo-" + company.id}>{logo}</span>
                        <span className="company-info"><strong>{company.name}</strong><small>{company.stock_code} · {company.market}</small></span>
                        <span className="checkmark">{checked ? "✓" : ""}</span>
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="field-block period-fields">
                <div className="select-field">
                  <label htmlFor="period-start">분석 기간</label>
                  <div className="select-row">
                    <select id="period-start" value={periodStart} onChange={(event) => setPeriodStart(event.target.value)}>
                      {[2022, 2023, 2024].map((year) => <option key={year} value={year}>{year}년</option>)}
                    </select>
                    <span className="range-separator">—</span>
                    <select aria-label="분석 종료 연도" value={periodEnd} onChange={(event) => setPeriodEnd(event.target.value)}>
                      {[2022, 2023, 2024].map((year) => <option key={year} value={year}>{year}년</option>)}
                    </select>
                  </div>
                </div>
                <div className="select-field"><label htmlFor="as-of">자료 기준일</label><input id="as-of" type="date" value={asOf} onChange={(event) => setAsOf(event.target.value)} /></div>
              </div>

              <div className="field-block">
                <div className="field-heading"><label htmlFor="question">조사 질문 <span className="required">*</span></label><span className="field-help">질문을 구체적으로 적어 주세요</span></div>
                <div className="question-wrap">
                  <textarea id="question" value={question} maxLength={500} onChange={(event) => setQuestion(event.target.value)} placeholder={DEFAULT_QUESTION} rows={3} />
                  <span className="character-count">{question.length} / 500</span>
                </div>
              </div>

              {error && <div className="error-message" role="alert"><span>!</span>{error}</div>}
              <div className="form-footer">
                <span className="scope-note"><span className="lock-icon">⌑</span> 공개 자료 · 시연용 고정 데이터</span>
                <button className="primary-button" type="submit" disabled={busy || companies.length === 0}>
                  {busy ? <><span className="button-spinner" /> 분석 중</> : <>리서치 시작 <span>→</span></>}
                </button>
              </div>
            </form>

            <aside className="workflow-card">
              <div className="section-kicker">HOW IT WORKS</div>
              <h3>질문부터 근거까지<br />한 흐름으로 확인합니다.</h3>
              <div className="workflow-list">
                <div className="workflow-step"><div className="workflow-index">01</div><div><strong>기업·기간 확정</strong><p>종목코드와 기준일을 함께 고정합니다.</p></div></div>
                <div className="workflow-connector" />
                <div className="workflow-step"><div className="workflow-index">02</div><div><strong>공시·IR·발표 검색</strong><p>질문에 맞는 문서와 재무 값을 찾습니다.</p></div></div>
                <div className="workflow-connector" />
                <div className="workflow-step"><div className="workflow-index">03</div><div><strong>값과 근거 검증</strong><p>기간·연결 범위·통화와 출처 차이를 표시합니다.</p></div></div>
                <div className="workflow-connector" />
                <div className="workflow-step"><div className="workflow-index final">✓</div><div><strong>리포트와 PDF</strong><p>화면과 같은 값·기준일·출처를 저장합니다.</p></div></div>
              </div>
              <div className="workflow-foot"><span>●</span> 데이터 기준 FY2022–FY2024</div>
            </aside>
          </section>

          {run && (
            <section className="progress-card no-print" aria-live="polite">
              <div className="progress-copy"><span className={"status-dot status-" + run.status} /><div><strong>{run.stage || "분석 준비 중"}</strong><small>{run.message || "요청을 처리하고 있습니다."}</small></div></div>
              <div className="progress-track"><span style={{ width: (run.progress || 0) + "%" }} /></div>
              <strong className="progress-number">{run.progress || 0}%</strong>
            </section>
          )}

          {report ? (
            <section className="report-section" id="report">
              <div className="report-heading">
                <div>
                  <div className="section-kicker">02 · ANALYSIS RESULT</div><h2>리서치 리포트</h2>
                  <p>{report.companies.map((company) => company.name).join(" · ")} <span> / </span> FY{report.request.period_start}{report.request.period_start !== report.request.period_end ? "–" + report.request.period_end : ""} <span> / 기준일 {report.request.as_of}</span></p>
                </div>
                <div className="report-actions no-print">
                  <span className={"result-status " + report.status}>{report.status === "partial" ? "부분 완료" : "완료"}</span>
                  <button className="secondary-button" type="button" onClick={downloadPdf}>↓ PDF 저장</button>
                </div>
              </div>

              <div className="notice-bar"><span className="notice-icon">i</span><p>{report.data_notice}</p></div>
              <div className="summary-card">
                <div className="summary-title"><span className="sparkle">✦</span><strong>핵심 요약</strong><small>근거가 연결된 시연 결과</small></div>
                <div className="summary-points">
                  {report.summary.map((item, index) => (
                    <div className="summary-point" key={item.kind + "-" + index}>
                      <span className="bullet-number">{String(index + 1).padStart(2, "0")}</span><p>{item.text} <CitationBadges ids={item.source_ids} /></p>
                    </div>
                  ))}
                </div>
              </div>

              <div className="result-section-heading">
                <div><div className="section-kicker">FINANCIAL SNAPSHOT</div><h3>재무 비교 <span>연결 기준 · 원화</span></h3></div>
                <span className="period-tag">FY{report.request.period_start}–FY{report.request.period_end}</span>
              </div>

              {latestYearRows.length > 0 && (
                <div className="metric-cards">
                  {latestYearRows.map((row) => {
                    const logo = row.company_name === "NAVER" ? "N" : row.company_name === "카카오" ? "K" : "S";
                    return (
                      <article className="metric-card" key={row.company_id + "-" + row.year}>
                        <div className="metric-card-top"><span className={"company-logo mini logo-" + row.company_id}>{logo}</span><span className="metric-company">{row.company_name}</span><span className="metric-stock">{row.stock_code}</span></div>
                        <small>FY{row.year} 연결 매출</small><strong className="metric-value">{moneyInTrillion(row.revenue_krw)}<i>원</i></strong>
                        <div className="metric-meta"><span>영업이익 <b>{moneyInTrillion(row.operating_profit_krw)}원</b></span><span>이익률 <b>{row.operating_margin_percent.toFixed(1)}%</b></span></div>
                        <div className="metric-source"><CitationBadges ids={[row.source_id]} /></div>
                      </article>
                    );
                  })}
                </div>
              )}

              <div className="detail-grid">
                <article className="detail-card financial-table-card">
                  <div className="detail-heading"><div><span className="detail-icon blue">₩</span><div><strong>연도별 재무 데이터</strong><small>동일한 연도·연결 기준의 값만 나란히 표시합니다.</small></div></div></div>
                  <div className="table-scroll">
                    <table>
                      <thead><tr><th>기업</th><th>회계연도</th><th>매출</th><th>영업이익</th><th>이익률</th><th>근거</th></tr></thead>
                      <tbody>
                        {report.metrics.map((row) => (
                          <tr key={row.company_id + "-" + row.year}>
                            <td><strong>{row.company_name}</strong><small>{row.stock_code}</small></td><td>FY{row.year}</td>
                            <td>{moneyFull(row.revenue_krw)}</td><td className={row.operating_profit_krw < 0 ? "negative-value" : ""}>{moneyFull(row.operating_profit_krw)}</td>
                            <td><span className={"margin-pill" + (row.operating_margin_percent < 0 ? " negative" : "")}>{row.operating_margin_percent.toFixed(1)}%</span></td><td><CitationBadges ids={[row.source_id]} /></td>
                          </tr>
                        ))}
                        {!report.metrics.length && <tr><td colSpan="6" className="empty-cell">기준일에 이용할 수 있는 재무 자료가 없습니다.</td></tr>}
                      </tbody>
                    </table>
                  </div>
                </article>

                <article className="detail-card validation-card">
                  <div className="detail-heading"><div><span className="detail-icon violet">✓</span><div><strong>검증 및 확인 사항</strong><small>자동 검증한 기준과 추가 확인 항목</small></div></div></div>
                  <div className="validation-list">
                    {report.validations.map((item) => {
                      const discrepancy = report.discrepancies.find((entry) => entry.id === item.id);
                      return (
                        <div className="validation-row" key={item.id}>
                          <span className={"validation-check " + (item.status === "통과" ? "passed" : "review")}>{item.status === "통과" ? "✓" : "!"}</span>
                          <div><strong>{item.label}</strong><p>{item.detail} <CitationBadges ids={discrepancy ? discrepancy.source_ids : []} /></p></div>
                        </div>
                      );
                    })}
                    {report.missing_items.map((item, index) => <div className="validation-row" key={"missing-" + index}><span className="validation-check review">!</span><div><strong>자료 누락</strong><p>{item}</p></div></div>)}
                  </div>
                </article>
              </div>

              <article className="detail-card timeline-card">
                <div className="detail-heading"><div><span className="detail-icon green">✦</span><div><strong>AI·제품 발표 타임라인</strong><small>회사 발표와 공개일을 기준으로 정리했습니다.</small></div></div><span className="timeline-count">{report.events.length}건 확인</span></div>
                <div className="timeline-list">
                  {report.events.map((event) => (
                    <div className="timeline-item" key={event.company_id + "-" + event.date + "-" + event.title}>
                      <div className="timeline-date">{event.date}</div><div className="timeline-marker"><i /></div>
                      <div className="timeline-content">
                        <div className="timeline-title-row"><strong>{event.title}</strong><span>{event.company_name}</span></div>
                        <p>{event.summary}</p><div className="timeline-meta"><span>{event.kind}</span><CitationBadges ids={event.source_ids} /></div>
                      </div>
                    </div>
                  ))}
                  {!report.events.length && <div className="empty-timeline">선택한 기간에 해당하는 발표 자료가 없습니다.</div>}
                </div>
              </article>

              <article className="detail-card sources-card" id="sources">
                <div className="detail-heading"><div><span className="detail-icon amber">↗</span><div><strong>근거 문서</strong><small>원문 링크와 문서 위치를 열어 검토할 수 있습니다.</small></div></div><span className="source-count">{report.sources.length}개 출처</span></div>
                <div className="source-list">
                  {report.sources.map((source) => (
                    <div className="source-row" id={"source-" + source.id} key={source.id}>
                      <span className="source-id">{source.id}</span>
                      <div className="source-details">
                        <div className="source-title-row"><strong>{source.title}</strong><span>{source.source_type}</span></div>
                        <p>{source.excerpt}</p><div className="source-meta"><span>공개일 {source.published_at}</span><span>위치: {source.location}</span></div>
                      </div>
                      <a className="source-open" href={source.url} target="_blank" rel="noreferrer" aria-label={source.title + " 원문 열기"}>↗</a>
                    </div>
                  ))}
                  {!report.sources.length && <div className="empty-cell">검색된 출처가 없습니다.</div>}
                </div>
              </article>
              <footer className="report-footer"><span>리포트 ID · {report.id}</span><span>모든 사실 문장은 연결된 근거 문서에서 확인해 주세요.</span></footer>
            </section>
          ) : (
            <section className="empty-report" id="report">
              <div className="empty-illustration"><span>R</span><i /><i /><i /></div>
              <div><strong>리서치 결과가 여기에 표시됩니다.</strong><p>기업과 기간을 선택하고 질문을 입력한 뒤 분석을 시작하세요.</p></div>
              <div className="empty-report-meta"><span>공시·재무</span><span>AI 발표</span><span>근거 리포트</span></div>
            </section>
          )}

          <footer className="page-footer no-print"><span>RESEARCH ROOM · 6TEAM POC</span><span>공개 자료 기반 시연 · 기준일과 출처를 함께 확인하세요.</span></footer>
        </div>
      </main>
    </div>
  );
}

createRoot(document.getElementById("root")).render(<App />);
