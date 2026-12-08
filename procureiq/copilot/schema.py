"""Validation boundaries for local procurement decision support."""
from datetime import date, datetime, timezone
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

ProjectID = Annotated[str, StringConstraints(pattern=r"^P[0-9]{6}$")]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]
Intent = Literal["auto", "analytics", "knowledge", "policy", "quality", "detective", "prevention", "twin", "benchmark", "briefing", "attention", "consistency", "missing", "policy_history", "impact", "preventive_review", "management"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Package(StrictModel):
    country: Text
    sector: Text
    category: Text
    method: Text
    estimated_value: float = Field(ge=0)
    currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
    planned_duration_days: int = Field(gt=0, le=10000)
    description: Text
    project_characteristics: Text
    risk_information: Text
    stage: Text = "planning"
    institution: Text = "unspecified"
    market_context: Text = "unspecified"


class Triangle(StrictModel):
    low: float = Field(ge=0, le=10000)
    mode: float = Field(ge=0, le=10000)
    high: float = Field(ge=0, le=10000)


class Activity(StrictModel):
    duration: Annotated[float, Field(ge=0, le=10000)] | Triangle
    buffer: float = Field(default=0, ge=0, le=10000)
    after: dict[Text, Annotated[float, Field(ge=0, le=10000)]] = Field(default_factory=dict, max_length=24)


class Scenario(StrictModel):
    name: Text
    resource_assumptions: Text | None = None
    mitigation_assumptions: Text | None = None
    activities: dict[Text, Activity] = Field(min_length=1, max_length=24)
    schedule_buffer: float = Field(default=0, ge=0, le=10000)


class Simulation(StrictModel):
    start_date: date | None = None
    shock_activity: Text | None = None
    shock_days: float = Field(default=0, ge=0, le=10000)
    seed: int = Field(ge=0, le=2**32-1)
    trials: int = Field(ge=1, le=20000)
    deadline_days: float = Field(ge=0, le=10000)
    scenarios: list[Scenario] = Field(min_length=1, max_length=4)


class AttentionWeights(StrictModel):
    exposure: float = Field(default=1, ge=0, le=10)
    closing: float = Field(default=1, ge=0, le=10)
    concern: float = Field(default=1, ge=0, le=10)


class Request(StrictModel):
    question: str = Field(min_length=1, max_length=2000)
    intent: Intent = "auto"
    project_id: ProjectID | None = None
    contract_id: Annotated[str, StringConstraints(pattern=r"^DS00005:[0-9]+$")] | None = None
    weights: AttentionWeights = Field(default_factory=AttentionWeights)
    as_of: AwareDatetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    region: Text | None = None
    category: Text | None = None
    method: Text | None = None
    country_key: Text | None = None
    group_by: Literal["total","year","region","country","category","method"] = "total"
    metric: Literal["awards","supplier_concentration","notices"] = "awards"
    year: int | None = Field(default=None, ge=2000, le=2100)
    limit: int = Field(default=4, ge=1, le=10)
    package: Package | None = None
    simulation: Simulation | None = None


class Passport(StrictModel):
    claim_id: str
    evidence_type: Literal["document", "structured", "graph", "simulation"]
    project_id: ProjectID | None = None
    contract_id: str | None = None
    document_id: str | None = None
    document_version: str | None = None
    original_passage: str | None = None
    record_reference: str
    page: int | None = Field(default=None, ge=1)
    section: str | None = None
    source_url: str | None = None
    publication_date: str | None = None
    attribution_scope: str
    verification_status: str
    retrieval_timestamp: AwareDatetime | None = None
    algorithm_version: str
    policy_edition: str | None = None
    policy_effective_date: str | None = None


class Finding(StrictModel):
    claim_id: str
    text: str
    evidence: Passport
    values: dict = Field(default_factory=dict)


class Response(StrictModel):
    question: str
    intent: str
    mode: Literal["deterministic_extractive"]
    execution_status: Literal["answered", "abstained"]
    executive_summary: str
    verified_numerical_findings: list[Finding] = Field(default_factory=list)
    relevant_historical_precedents: list[Finding] = Field(default_factory=list)
    documented_risks: list[Finding] = Field(default_factory=list)
    proposed_actions: list[Finding] = Field(default_factory=list)
    chronological_claim_ids: list[str] = Field(default_factory=list)
    supporting_evidence: list[Finding] = Field(default_factory=list)
    conflicting_evidence: list[Finding] = Field(default_factory=list)
    information_gaps: list[str] = Field(default_factory=list)
    confidence_limitations: list[str]
    human_review_requirements: list[str]
    tools_called: list[str]
    provider_status: str
    validation: dict[str,int]
