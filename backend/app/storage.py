"""Small relational repository for the research POC.

SQLite is the zero-configuration local option. Set DATABASE_URL to a
PostgreSQL SQLAlchemy URL when running against the target database.
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    BigInteger,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    event,
    select,
)
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha256(value: Any) -> str:
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


def _default_database_url() -> str:
    configured = os.getenv("DATABASE_URL")
    if configured:
        return configured
    db_path = Path(__file__).resolve().parents[1] / "data" / "ai_research_poc.db"
    return f"sqlite:///{db_path}"


class Base(DeclarativeBase):
    pass


class Company(Base):
    __tablename__ = "companies"

    id: Mapped[str] = mapped_column("company_id", String(80), primary_key=True)
    name: Mapped[str] = mapped_column("name_ko", String(200), nullable=False)
    stock_code: Mapped[str | None] = mapped_column(String(6))
    corp_code: Mapped[str | None] = mapped_column(String(8), unique=True)
    market: Mapped[str | None] = mapped_column(String(40))
    sector: Mapped[str | None] = mapped_column(String(120))
    summary: Mapped[str | None] = mapped_column(Text)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class CompanyAlias(Base):
    __tablename__ = "company_aliases"
    __table_args__ = (UniqueConstraint("company_id", "normalized_alias"),)

    id: Mapped[str] = mapped_column("alias_id", String(100), primary_key=True)
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.company_id"), nullable=False)
    alias: Mapped[str] = mapped_column(String(200), nullable=False)
    normalized_alias: Mapped[str] = mapped_column(String(200), nullable=False)
    language: Mapped[str] = mapped_column(String(12), nullable=False, default="ko")
    alias_type: Mapped[str] = mapped_column(String(40), nullable=False, default="official_name")
    verification_status: Mapped[str] = mapped_column(String(30), nullable=False, default="seeded")
    source: Mapped[str] = mapped_column(String(100), nullable=False, default="demo.json")


class SourceRegistry(Base):
    __tablename__ = "source_registry"

    id: Mapped[str] = mapped_column("source_registry_id", String(160), primary_key=True)
    provider: Mapped[str] = mapped_column(String(200), nullable=False)
    source_type: Mapped[str] = mapped_column(String(80), nullable=False)
    policy_url: Mapped[str | None] = mapped_column(Text)
    allowed_fields: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    storage_allowed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    index_allowed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (UniqueConstraint("source_registry_id", "canonical_url"),)

    id: Mapped[str] = mapped_column("document_id", String(100), primary_key=True)
    company_id: Mapped[str | None] = mapped_column(ForeignKey("companies.company_id"))
    source_registry_id: Mapped[str] = mapped_column(
        ForeignKey("source_registry.source_registry_id"), nullable=False
    )
    legacy_source_key: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    external_id: Mapped[str | None] = mapped_column(String(200))
    canonical_url: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    document_type: Mapped[str] = mapped_column(String(100), nullable=False)
    location: Mapped[str | None] = mapped_column(Text)
    excerpt: Mapped[str | None] = mapped_column(Text)


class DocumentVersion(Base):
    __tablename__ = "document_versions"
    __table_args__ = (
        UniqueConstraint("document_id", "version_no"),
        UniqueConstraint("document_id", "content_sha256"),
    )

    id: Mapped[str] = mapped_column("version_id", String(160), primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.document_id"), nullable=False)
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    canonical_url: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    document_type: Mapped[str] = mapped_column(String(100), nullable=False)
    location: Mapped[str | None] = mapped_column(Text)
    excerpt: Mapped[str | None] = mapped_column(Text)
    published_at: Mapped[date | None] = mapped_column(Date)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    raw_object_key: Mapped[str | None] = mapped_column(Text)
    supersedes_id: Mapped[str | None] = mapped_column(ForeignKey("document_versions.version_id"))
    access_status: Mapped[str] = mapped_column(String(40), nullable=False, default="metadata_only")


class IngestionBatch(Base):
    __tablename__ = "ingestion_batches"

    id: Mapped[str] = mapped_column("batch_id", String(100), primary_key=True)
    connector: Mapped[str] = mapped_column(String(120), nullable=False)
    request_key: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(40), nullable=False)


class IngestionItem(Base):
    __tablename__ = "ingestion_items"
    __table_args__ = (UniqueConstraint("batch_id", "source_ref"),)

    id: Mapped[str] = mapped_column("item_id", String(120), primary_key=True)
    batch_id: Mapped[str] = mapped_column(ForeignKey("ingestion_batches.batch_id"), nullable=False)
    source_ref: Mapped[str] = mapped_column(String(200), nullable=False)
    document_id: Mapped[str | None] = mapped_column(ForeignKey("documents.document_id"))
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(80))
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FinancialFact(Base):
    __tablename__ = "financial_facts"
    __table_args__ = (
        UniqueConstraint("version_id", "source_row_key"),
        Index("ix_financial_facts_company_period", "company_id", "fiscal_year", "account_code", "scope"),
    )

    id: Mapped[str] = mapped_column("fact_id", String(220), primary_key=True)
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.company_id"), nullable=False)
    version_id: Mapped[str] = mapped_column(ForeignKey("document_versions.version_id"), nullable=False)
    source_row_key: Mapped[str] = mapped_column(String(160), nullable=False)
    fiscal_year: Mapped[int] = mapped_column(Integer, nullable=False)
    fiscal_quarter: Mapped[int | None] = mapped_column(Integer)
    period_type: Mapped[str] = mapped_column(String(24), nullable=False, default="FY")
    period_start: Mapped[date | None] = mapped_column(Date)
    period_end: Mapped[date | None] = mapped_column(Date)
    account_code: Mapped[str] = mapped_column(String(80), nullable=False)
    metric: Mapped[str] = mapped_column(String(100), nullable=False)
    original_value: Mapped[Decimal] = mapped_column(Numeric(38, 6), nullable=False)
    original_unit: Mapped[str] = mapped_column(String(40), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False)
    normalized_value_krw: Mapped[int] = mapped_column(BigInteger, nullable=False)
    scope: Mapped[str] = mapped_column(String(30), nullable=False)
    source_location: Mapped[str | None] = mapped_column(Text)
    comparison_basis: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class FactDiscrepancy(Base):
    __tablename__ = "fact_discrepancies"

    id: Mapped[str] = mapped_column("discrepancy_id", String(160), primary_key=True)
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.company_id"), nullable=False)
    fiscal_year: Mapped[int] = mapped_column(Integer, nullable=False)
    account_code: Mapped[str] = mapped_column(String(80), nullable=False)
    scope: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    selected_fact_id: Mapped[str | None] = mapped_column(ForeignKey("financial_facts.fact_id"))
    policy_version: Mapped[str] = mapped_column(String(40), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    reviewer: Mapped[str | None] = mapped_column(String(120))


class DiscrepancyFact(Base):
    __tablename__ = "discrepancy_facts"

    discrepancy_id: Mapped[str] = mapped_column(
        ForeignKey("fact_discrepancies.discrepancy_id"), primary_key=True
    )
    fact_id: Mapped[str] = mapped_column(ForeignKey("financial_facts.fact_id"), primary_key=True)
    comparison_role: Mapped[str] = mapped_column(String(40), nullable=False)


class CompanyEvent(Base):
    __tablename__ = "company_events"

    id: Mapped[str] = mapped_column("event_id", String(120), primary_key=True)
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.company_id"), nullable=False)
    version_id: Mapped[str] = mapped_column(ForeignKey("document_versions.version_id"), nullable=False)
    event_date: Mapped[date] = mapped_column(Date, nullable=False)
    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    source_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    source_location: Mapped[str | None] = mapped_column(Text)


class ResearchRun(Base):
    __tablename__ = "research_runs"

    id: Mapped[str] = mapped_column("run_id", String(100), primary_key=True)
    requester: Mapped[str] = mapped_column(String(120), nullable=False)
    request_key: Mapped[str] = mapped_column(String(180), nullable=False, unique=True)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    request_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    companies: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    period_start: Mapped[int] = mapped_column(Integer, nullable=False)
    period_end: Mapped[int] = mapped_column(Integer, nullable=False)
    cutoff_date: Mapped[date] = mapped_column(Date, nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(40), nullable=False, default="rules-v1")
    schema_version: Mapped[str] = mapped_column(String(40), nullable=False, default="poc-v1")
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    stage: Mapped[str] = mapped_column(String(120), nullable=False)
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    missing_items: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    report_id: Mapped[str | None] = mapped_column(String(100))
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class RunSourceVersion(Base):
    __tablename__ = "run_source_versions"

    run_id: Mapped[str] = mapped_column(ForeignKey("research_runs.run_id"), primary_key=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("document_versions.version_id"), primary_key=True)
    retrieval_role: Mapped[str] = mapped_column(String(60), nullable=False)
    selected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    cutoff_check: Mapped[str] = mapped_column(String(40), nullable=False)


class ResearchReport(Base):
    __tablename__ = "reports"

    id: Mapped[str] = mapped_column("report_id", String(100), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("research_runs.run_id"), nullable=False)
    report_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    content_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ReportClaim(Base):
    __tablename__ = "report_claims"

    id: Mapped[str] = mapped_column("claim_id", String(180), primary_key=True)
    report_id: Mapped[str] = mapped_column(ForeignKey("reports.report_id"), nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    claim_type: Mapped[str] = mapped_column(String(40), nullable=False)
    claim_text: Mapped[str] = mapped_column(Text, nullable=False)
    verification_status: Mapped[str] = mapped_column(String(40), nullable=False)


class EvidenceRef(Base):
    __tablename__ = "evidence_refs"

    id: Mapped[str] = mapped_column("evidence_ref_id", String(240), primary_key=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("report_claims.claim_id"), nullable=False)
    version_id: Mapped[str | None] = mapped_column(ForeignKey("document_versions.version_id"))
    fact_id: Mapped[str | None] = mapped_column(ForeignKey("financial_facts.fact_id"))
    chunk_id: Mapped[str | None] = mapped_column(ForeignKey("document_chunks.chunk_id"))
    page_or_section: Mapped[str | None] = mapped_column(Text)
    quoted_fact: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(40), nullable=False)


class DocumentChunk(Base):
    __tablename__ = "document_chunks"
    __table_args__ = (
        UniqueConstraint("version_id", "chunk_no"),
        UniqueConstraint("version_id", "content_hash"),
    )

    id: Mapped[str] = mapped_column("chunk_id", String(200), primary_key=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("document_versions.version_id"), nullable=False)
    company_id: Mapped[str | None] = mapped_column(ForeignKey("companies.company_id"))
    chunk_no: Mapped[int] = mapped_column(Integer, nullable=False)
    section_path: Mapped[str | None] = mapped_column(Text)
    page_no: Mapped[int | None] = mapped_column(Integer)
    published_at: Mapped[date | None] = mapped_column(Date)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    index_status: Mapped[str] = mapped_column(String(40), nullable=False)


class DatabaseStore:
    """Repository and startup loader used by the FastAPI process."""

    def __init__(self, database_url: str | None = None) -> None:
        self.database_url = database_url or _default_database_url()
        kwargs: dict[str, Any] = {"future": True, "pool_pre_ping": True}
        if self.database_url.startswith("sqlite"):
            kwargs["connect_args"] = {"check_same_thread": False}
        self.engine: Engine = create_engine(self.database_url, **kwargs)
        if self.database_url.startswith("sqlite"):
            event.listen(self.engine, "connect", self._enable_sqlite_foreign_keys)
        self.Session = sessionmaker(bind=self.engine, expire_on_commit=False)

    @staticmethod
    def _enable_sqlite_foreign_keys(connection: Any, _record: Any) -> None:
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    @property
    def backend_name(self) -> str:
        return self.engine.dialect.name

    def initialize(self) -> None:
        Base.metadata.create_all(self.engine)

    def seed_and_load(self, demo_data: dict[str, Any]) -> dict[str, Any]:
        self._seed(demo_data)
        return self._load_corpus()

    def _seed(self, demo_data: dict[str, Any]) -> None:
        version_ids: dict[str, str] = {}
        batch_hash = _sha256(demo_data)
        batch_id = f"demo-json-{batch_hash[:20]}"
        now = _now()

        with self.Session.begin() as session:
            for index, company in enumerate(demo_data["companies"]):
                record = session.get(Company, company["id"])
                if record is None:
                    record = Company(
                        id=company["id"],
                        name=company["name"],
                        stock_code=company["stock_code"],
                        market=company.get("market"),
                        sector=company.get("sector"),
                        summary=company.get("summary"),
                        sort_order=index,
                    )
                    session.add(record)
                alias_key = f"official:{company['id']}"
                if session.get(CompanyAlias, alias_key) is None:
                    session.add(
                        CompanyAlias(
                            id=alias_key,
                            company_id=company["id"],
                            alias=company["name"],
                            normalized_alias=company["name"].strip().casefold(),
                            verification_status="seeded_from_demo",
                        )
                    )

            for source in demo_data["sources"]:
                host = urlparse(source["url"]).hostname or "unknown"
                registry_id = f"provider:{host.lower()}"
                if session.get(SourceRegistry, registry_id) is None:
                    session.add(
                        SourceRegistry(
                            id=registry_id,
                            provider=host.removeprefix("www."),
                            source_type="official_public_source",
                            allowed_fields=[
                                "title",
                                "source_type",
                                "published_at",
                                "location",
                                "url",
                                "excerpt",
                                "search_text",
                            ],
                            storage_allowed=False,
                            index_allowed=True,
                        )
                    )
                document = session.get(Document, source["id"])
                if document is None:
                    document = Document(
                        id=source["id"],
                        company_id=source.get("company_id"),
                        source_registry_id=registry_id,
                        legacy_source_key=source["id"],
                        canonical_url=source["url"],
                        title=source["title"],
                        document_type=source["source_type"],
                        location=source.get("location"),
                        excerpt=source.get("excerpt"),
                    )
                    session.add(document)

                digest = _sha256(source)
                version = session.scalar(
                    select(DocumentVersion).where(
                        DocumentVersion.document_id == source["id"],
                        DocumentVersion.content_sha256 == digest,
                    )
                )
                if version is None:
                    previous = session.scalar(
                        select(DocumentVersion)
                        .where(DocumentVersion.document_id == source["id"])
                        .order_by(DocumentVersion.version_no.desc())
                    )
                    next_version = previous.version_no + 1 if previous else 1
                    version = DocumentVersion(
                        id=f"{source['id']}:v{next_version}:{digest[:12]}",
                        document_id=source["id"],
                        version_no=next_version,
                        content_sha256=digest,
                        canonical_url=source["url"],
                        title=source["title"],
                        document_type=source["source_type"],
                        location=source.get("location"),
                        excerpt=source.get("excerpt"),
                        published_at=date.fromisoformat(source["published_at"])
                        if source.get("published_at")
                        else None,
                        ingested_at=now,
                        raw_object_key=None,
                        supersedes_id=previous.id if previous else None,
                        access_status="metadata_only",
                    )
                    session.add(version)
                version_ids[source["id"]] = version.id
                search_text = "\n".join(
                    part for part in (source.get("excerpt", ""), source.get("search_text", "")) if part
                )
                chunk_hash = hashlib.sha256(search_text.encode("utf-8")).hexdigest()
                chunk_exists = session.scalar(
                    select(DocumentChunk.id).where(
                        DocumentChunk.version_id == version.id,
                        DocumentChunk.content_hash == chunk_hash,
                    )
                )
                if chunk_exists is None:
                    session.add(
                        DocumentChunk(
                            id=f"{version.id}:chunk:0",
                            version_id=version.id,
                            company_id=source.get("company_id"),
                            chunk_no=0,
                            section_path=source.get("location"),
                            published_at=date.fromisoformat(source["published_at"])
                            if source.get("published_at")
                            else None,
                            text=search_text,
                            content_hash=chunk_hash,
                            index_status="indexed_keyword_poc",
                        )
                    )

            if session.get(IngestionBatch, batch_id) is None:
                session.add(
                    IngestionBatch(
                        id=batch_id,
                        connector="demo-json-seed",
                        request_key=f"demo-json:{batch_hash}",
                        requested_at=now,
                        started_at=now,
                        finished_at=now,
                        status="completed",
                    )
                )
            for source in demo_data["sources"]:
                item_id = f"{batch_id}:{source['id']}"
                if session.get(IngestionItem, item_id) is None:
                    session.add(
                        IngestionItem(
                            id=item_id,
                            batch_id=batch_id,
                            source_ref=source["id"],
                            document_id=source["id"],
                            status="imported",
                            retry_count=0,
                            processed_at=now,
                        )
                    )

            for row in demo_data["financials"]:
                source = next(item for item in demo_data["sources"] if item["id"] == row["source_id"])
                version_id = version_ids[row["source_id"]]
                for metric, account_code, amount_key in (
                    ("매출", "REVENUE", "revenue_krw"),
                    ("영업이익", "OPERATING_PROFIT", "operating_profit_krw"),
                ):
                    amount = int(row[amount_key])
                    original_unit = "KRW"
                    original_value = str(amount)
                    if row["company_id"] == "kakao" and row["year"] == 2024:
                        original_unit = "백만원"
                        original_value = str(amount // 1_000_000)
                    self._add_fact(
                        session,
                        fact_id=f"{row['company_id']}:{row['year']}:{account_code}:{version_id}",
                        company_id=row["company_id"],
                        version_id=version_id,
                        source_id=row["source_id"],
                        year=row["year"],
                        metric=metric,
                        account_code=account_code,
                        original_value=original_value,
                        original_unit=original_unit,
                        normalized_value=amount,
                        scope=row["scope"],
                        currency=row["currency"],
                        source_location=source.get("location"),
                        comparison_basis=True,
                    )

            # Keep the three source values for Kakao FY2024 as separate facts.
            alternate_values = {
                "S08": {"REVENUE": 78_738, "OPERATING_PROFIT": 4_915},
                "S09": {"REVENUE": 78_716, "OPERATING_PROFIT": 4_602},
            }
            for source_id, metrics in alternate_values.items():
                source = next(item for item in demo_data["sources"] if item["id"] == source_id)
                for account_code, original_value in metrics.items():
                    multiplier = 100_000_000
                    metric = "매출" if account_code == "REVENUE" else "영업이익"
                    self._add_fact(
                        session,
                        fact_id=f"kakao:2024:{account_code}:{version_ids[source_id]}",
                        company_id="kakao",
                        version_id=version_ids[source_id],
                        source_id=source_id,
                        year=2024,
                        metric=metric,
                        account_code=account_code,
                        original_value=str(original_value),
                        original_unit="억원",
                        normalized_value=original_value * multiplier,
                        scope="연결",
                        currency="KRW",
                        source_location=source.get("location"),
                        comparison_basis=False,
                    )

            for discrepancy in demo_data["discrepancies"]:
                item = session.get(FactDiscrepancy, discrepancy["id"])
                if item is None:
                    item = FactDiscrepancy(
                        id=discrepancy["id"],
                        company_id=discrepancy["company_id"],
                        fiscal_year=discrepancy["year"],
                        account_code="OPERATING_PROFIT",
                        scope="연결",
                        status="needs_review",
                        selected_fact_id=None,
                        policy_version="poc-display-s18-v1",
                        reason=discrepancy["message"],
                    )
                    session.add(item)
                for source_id in discrepancy["source_ids"]:
                    fact_id = (
                        f"{discrepancy['company_id']}:{discrepancy['year']}:"
                        f"OPERATING_PROFIT:{version_ids[source_id]}"
                    )
                    if session.get(DiscrepancyFact, (discrepancy["id"], fact_id)) is None:
                        session.add(
                            DiscrepancyFact(
                                discrepancy_id=discrepancy["id"],
                                fact_id=fact_id,
                                comparison_role="display_basis" if source_id == "S18" else "comparison",
                            )
                        )

            for index, item in enumerate(demo_data["events"]):
                event_id = f"demo-event:{index + 1}"
                if session.get(CompanyEvent, event_id) is None:
                    source_ids = item["source_ids"]
                    first_source = source_ids[0]
                    first_source_record = next(
                        source for source in demo_data["sources"] if source["id"] == first_source
                    )
                    session.add(
                        CompanyEvent(
                            id=event_id,
                            company_id=item["company_id"],
                            version_id=version_ids[first_source],
                            event_date=date.fromisoformat(item["date"]),
                            event_type=item["kind"],
                            title=item["title"],
                            summary=item["summary"],
                            source_ids=source_ids,
                            source_location=first_source_record.get("location"),
                        )
                    )

    @staticmethod
    def _add_fact(
        session: Any,
        *,
        fact_id: str,
        company_id: str,
        version_id: str,
        source_id: str,
        year: int,
        metric: str,
        account_code: str,
        original_value: str,
        original_unit: str,
        normalized_value: int,
        scope: str,
        currency: str,
        source_location: str | None,
        comparison_basis: bool,
    ) -> None:
        if session.get(FinancialFact, fact_id) is not None:
            return
        if comparison_basis:
            previous_facts = session.scalars(
                select(FinancialFact).where(
                    FinancialFact.company_id == company_id,
                    FinancialFact.fiscal_year == year,
                    FinancialFact.account_code == account_code,
                    FinancialFact.comparison_basis.is_(True),
                )
            ).all()
            for previous in previous_facts:
                previous.comparison_basis = False
        session.add(
            FinancialFact(
                id=fact_id,
                company_id=company_id,
                version_id=version_id,
                source_row_key=f"{year}:{account_code}",
                fiscal_year=year,
                fiscal_quarter=None,
                period_type="FY",
                period_start=date(year, 1, 1),
                period_end=date(year, 12, 31),
                account_code=account_code,
                metric=metric,
                original_value=Decimal(original_value),
                original_unit=original_unit,
                currency=currency,
                normalized_value_krw=normalized_value,
                scope=scope,
                source_location=source_location,
                comparison_basis=comparison_basis,
            )
        )

    def _load_corpus(self) -> dict[str, Any]:
        with self.Session() as session:
            companies = session.scalars(select(Company).order_by(Company.sort_order)).all()
            sources = session.scalars(select(Document).order_by(Document.legacy_source_key)).all()
            source_payload: list[dict[str, Any]] = []
            source_by_id: dict[str, dict[str, Any]] = {}
            version_by_source: dict[str, str] = {}
            for document in sources:
                version = session.scalar(
                    select(DocumentVersion)
                    .where(DocumentVersion.document_id == document.id)
                    .order_by(DocumentVersion.version_no.desc())
                )
                if version is None:
                    continue
                chunks = session.scalars(
                    select(DocumentChunk).where(DocumentChunk.version_id == version.id)
                ).all()
                search_text = "\n".join(chunk.text for chunk in chunks)
                item = {
                    "id": document.legacy_source_key,
                    "company_id": document.company_id,
                    "title": version.title,
                    "source_type": version.document_type,
                    "published_at": version.published_at.isoformat() if version.published_at else None,
                    "location": version.location or "",
                    "url": version.canonical_url,
                    "excerpt": version.excerpt or "",
                    "search_text": search_text,
                }
                source_payload.append(item)
                source_by_id[item["id"]] = item
                version_by_source[item["id"]] = version.id

            facts = session.scalars(
                select(FinancialFact).where(FinancialFact.comparison_basis.is_(True))
            ).all()
            grouped: dict[tuple[str, int], dict[str, Any]] = {}
            for fact in facts:
                source = session.get(DocumentVersion, fact.version_id)
                document = session.get(Document, source.document_id) if source else None
                if document is None:
                    continue
                bucket = grouped.setdefault(
                    (fact.company_id, fact.fiscal_year),
                    {
                        "company_id": fact.company_id,
                        "year": fact.fiscal_year,
                        "scope": fact.scope,
                        "currency": fact.currency,
                        "source_id": document.legacy_source_key,
                    },
                )
                amount_key = "revenue_krw" if fact.account_code == "REVENUE" else "operating_profit_krw"
                bucket[amount_key] = fact.normalized_value_krw
            financials = [
                grouped[key]
                for key in sorted(grouped, key=lambda pair: (pair[0], pair[1]))
                if "revenue_krw" in grouped[key] and "operating_profit_krw" in grouped[key]
            ]

            events: list[dict[str, Any]] = []
            for item in session.scalars(select(CompanyEvent).order_by(CompanyEvent.event_date)).all():
                events.append(
                    {
                        "company_id": item.company_id,
                        "date": item.event_date.isoformat(),
                        "title": item.title,
                        "summary": item.summary,
                        "source_ids": item.source_ids,
                        "kind": item.event_type,
                    }
                )

            discrepancies: list[dict[str, Any]] = []
            for discrepancy in session.scalars(select(FactDiscrepancy)).all():
                joined = session.scalars(
                    select(DiscrepancyFact).where(
                        DiscrepancyFact.discrepancy_id == discrepancy.id
                    )
                ).all()
                source_ids: list[str] = []
                for link in joined:
                    fact = session.get(FinancialFact, link.fact_id)
                    version = session.get(DocumentVersion, fact.version_id) if fact else None
                    document = session.get(Document, version.document_id) if version else None
                    if document and document.legacy_source_key not in source_ids:
                        source_ids.append(document.legacy_source_key)
                discrepancies.append(
                    {
                        "id": discrepancy.id,
                        "company_id": discrepancy.company_id,
                        "year": discrepancy.fiscal_year,
                        "metric": "영업이익",
                        "message": discrepancy.reason,
                        "source_ids": source_ids,
                    }
                )

            return {
                "companies": [
                    {
                        "id": item.id,
                        "name": item.name,
                        "stock_code": item.stock_code,
                        "market": item.market,
                        "sector": item.sector,
                        "summary": item.summary,
                    }
                    for item in companies
                ],
                "sources": source_payload,
                "financials": financials,
                "events": events,
                "discrepancies": discrepancies,
            }

    @staticmethod
    def _run_dict(item: ResearchRun) -> dict[str, Any]:
        return {
            "id": item.id,
            "report_id": item.report_id,
            "status": item.status,
            "stage": item.stage,
            "progress": item.progress,
            "message": item.message,
            "created_at": item.created_at.isoformat(),
            "updated_at": item.updated_at.isoformat(),
            "request": item.request_json,
            "missing_items": item.missing_items or [],
            **({"error": item.error} if item.error else {}),
        }

    def create_run(
        self,
        run: dict[str, Any],
        *,
        request_hash: str,
        request_key: str,
    ) -> tuple[dict[str, Any], bool]:
        with self.Session.begin() as session:
            existing = session.scalar(select(ResearchRun).where(ResearchRun.request_key == request_key))
            if existing is not None:
                if existing.request_hash != request_hash:
                    raise ValueError("idempotency_conflict")
                return self._run_dict(existing), True
            request = run["request"]
            item = ResearchRun(
                id=run["id"],
                requester="demo-team",
                request_key=request_key,
                request_hash=request_hash,
                request_json=request,
                companies=request["company_ids"],
                period_start=request["period_start"],
                period_end=request["period_end"],
                cutoff_date=date.fromisoformat(request["as_of"]),
                status=run["status"],
                stage=run["stage"],
                progress=run["progress"],
                message=run["message"],
                missing_items=run.get("missing_items", []),
                report_id=run["report_id"],
                created_at=datetime.fromisoformat(run["created_at"]),
                updated_at=datetime.fromisoformat(run["updated_at"]),
            )
            session.add(item)
            session.flush()
            return self._run_dict(item), False

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self.Session() as session:
            item = session.get(ResearchRun, run_id)
            return self._run_dict(item) if item else None

    def update_run(self, run_id: str, **values: Any) -> None:
        with self.Session.begin() as session:
            item = session.get(ResearchRun, run_id)
            if item is None:
                return
            for key, value in values.items():
                if key in {"status", "stage", "progress", "message", "report_id", "error", "missing_items"}:
                    setattr(item, key, value)
            item.updated_at = _now()

    def recover_runs(self) -> list[str]:
        with self.Session.begin() as session:
            interrupted = session.scalars(
                select(ResearchRun).where(ResearchRun.status == "running")
            ).all()
            for item in interrupted:
                item.status = "failed"
                item.stage = "중단"
                item.progress = 100
                item.error = "서버가 재시작되어 진행 중이던 분석이 중단됐습니다. 다시 실행해 주세요."
                item.message = item.error
                item.updated_at = _now()
            queued = session.scalars(
                select(ResearchRun.id).where(ResearchRun.status == "queued").order_by(ResearchRun.created_at)
            ).all()
            return list(queued)

    def save_report(self, run_id: str, report: dict[str, Any]) -> None:
        content_hash = _sha256(report)
        now = _now()
        with self.Session.begin() as session:
            report_record = session.get(ResearchReport, report["id"])
            if report_record is None:
                report_record = ResearchReport(
                    id=report["id"],
                    run_id=run_id,
                    report_version=1,
                    status=report["status"],
                    content_hash=content_hash,
                    content_json=report,
                    created_at=now,
                )
                session.add(report_record)
                session.flush()
                source_index = {source["id"]: source for source in report.get("sources", [])}
                versions: dict[str, DocumentVersion] = {}
                for source_id in source_index:
                    document = session.get(Document, source_id)
                    if document:
                        version = session.scalar(
                            select(DocumentVersion)
                            .where(DocumentVersion.document_id == document.id)
                            .order_by(DocumentVersion.version_no.desc())
                        )
                        if version:
                            versions[source_id] = version
                            cutoff = date.fromisoformat(report["request"]["as_of"])
                            cutoff_ok = version.published_at is None or version.published_at <= cutoff
                            if session.get(RunSourceVersion, (run_id, version.id)) is None:
                                session.add(
                                    RunSourceVersion(
                                        run_id=run_id,
                                        version_id=version.id,
                                        retrieval_role="report_evidence",
                                        selected_at=now,
                                        cutoff_check="passed" if cutoff_ok else "excluded",
                                    )
                                )
                fact_index: dict[tuple[str, str, int, str], FinancialFact] = {}
                for fact in session.scalars(select(FinancialFact)).all():
                    version = session.get(DocumentVersion, fact.version_id)
                    document = session.get(Document, version.document_id) if version else None
                    if document:
                        fact_index[
                            (document.legacy_source_key, fact.version_id, fact.fiscal_year, fact.account_code)
                        ] = fact

                sequence = 0

                def add_claim(
                    claim_type: str,
                    claim_text: str,
                    source_ids: list[str],
                    fact_links: list[tuple[str, int, str]] | None = None,
                ) -> None:
                    nonlocal sequence
                    sequence += 1
                    claim_id = f"{report['id']}:claim:{sequence}"
                    usable = [source_id for source_id in source_ids if source_id in versions]
                    session.add(
                        ReportClaim(
                            id=claim_id,
                            report_id=report["id"],
                            sequence=sequence,
                            claim_type=claim_type,
                            claim_text=claim_text,
                            verification_status="supported" if usable else "needs_evidence",
                        )
                    )
                    session.flush()
                    linked_facts = fact_links or []
                    facts_by_source = {source_id for source_id, _, _ in linked_facts}
                    generic_sources = [source_id for source_id in usable if source_id not in facts_by_source]
                    for number, source_id in enumerate(generic_sources):
                        version = versions.get(source_id)
                        if not version:
                            continue
                        source = source_index[source_id]
                        chunk = session.scalar(
                            select(DocumentChunk)
                            .where(DocumentChunk.version_id == version.id)
                            .order_by(DocumentChunk.chunk_no)
                        )
                        session.add(
                            EvidenceRef(
                                id=f"{claim_id}:evidence:{number + 1}",
                                claim_id=claim_id,
                                version_id=version.id,
                                fact_id=None,
                                chunk_id=chunk.id if chunk else None,
                                page_or_section=source.get("location"),
                                quoted_fact=source.get("excerpt"),
                                status="linked",
                            )
                        )
                    for number, (source_id, year, account_code) in enumerate(linked_facts):
                        version = versions.get(source_id)
                        fact = fact_index.get((source_id, version.id, year, account_code)) if version else None
                        if not version or not fact:
                            continue
                        source = source_index[source_id]
                        chunk = session.scalar(
                            select(DocumentChunk)
                            .where(DocumentChunk.version_id == version.id)
                            .order_by(DocumentChunk.chunk_no)
                        )
                        session.add(
                            EvidenceRef(
                                id=f"{claim_id}:fact-evidence:{number + 1}",
                                claim_id=claim_id,
                                version_id=version.id,
                                fact_id=fact.id,
                                chunk_id=chunk.id if chunk else None,
                                page_or_section=source.get("location"),
                                quoted_fact=(
                                    f"{fact.metric}: {format(fact.original_value.normalize(), 'f')} {fact.original_unit} "
                                    f"(정규화 {fact.normalized_value_krw} KRW)"
                                ),
                                status="linked",
                            )
                        )

                for item in report.get("summary", []):
                    add_claim(item.get("kind", "summary"), item.get("text", ""), item.get("source_ids", []))
                for row in report.get("metrics", []):
                    source_id = row["source_id"]
                    text = (
                        f"FY{row['year']} {row['company_name']} 매출 {row['revenue_krw']} KRW, "
                        f"영업이익 {row['operating_profit_krw']} KRW"
                    )
                    add_claim(
                        "financial",
                        text,
                        [source_id],
                        [
                            (source_id, row["year"], "REVENUE"),
                            (source_id, row["year"], "OPERATING_PROFIT"),
                        ],
                    )
                for item in report.get("events", []):
                    add_claim(
                        "event",
                        f"{item['date']} {item['title']}: {item['summary']}",
                        item.get("source_ids", []),
                    )
                for item in report.get("discrepancies", []):
                    add_claim("discrepancy", item.get("message", ""), item.get("source_ids", []))

            run = session.get(ResearchRun, run_id)
            if run is not None:
                run.status = report["status"]
                run.stage = "완료"
                run.progress = 100
                run.message = "분석 결과를 저장했습니다."
                run.report_id = report["id"]
                run.missing_items = report.get("missing_items", [])
                run.updated_at = now

    def get_report(self, report_id: str) -> dict[str, Any] | None:
        with self.Session() as session:
            item = session.get(ResearchReport, report_id)
            return item.content_json if item else None

    def dispose(self) -> None:
        self.engine.dispose()
