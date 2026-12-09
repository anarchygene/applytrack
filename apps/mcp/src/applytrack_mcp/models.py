# GENERATED from apps/api/openapi.json by `uv run python -m scripts.gen_models`. Do not edit.

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, RootModel


class Stage(StrEnum):
    wishlist = "wishlist"
    applied = "applied"
    screening = "screening"
    interviewing = "interviewing"
    offer = "offer"
    accepted = "accepted"
    rejected = "rejected"
    withdrawn = "withdrawn"


class WorkMode(StrEnum):
    onsite = "onsite"
    hybrid = "hybrid"
    remote = "remote"


class Source(StrEnum):
    linkedin = "linkedin"
    company_site = "company_site"
    job_board = "job_board"
    referral = "referral"
    recruiter = "recruiter"
    career_fair = "career_fair"
    other = "other"


class Code(StrEnum):
    validation_failed = "validation_failed"
    unauthorized = "unauthorized"
    invalid_credentials = "invalid_credentials"
    insufficient_scope = "insufficient_scope"
    session_required = "session_required"
    not_found = "not_found"
    email_taken = "email_taken"
    stage_unchanged = "stage_unchanged"
    invalid_transition = "invalid_transition"
    token_limit_reached = "token_limit_reached"
    precondition_failed = "precondition_failed"
    rate_limited = "rate_limited"
    ai_daily_limit = "ai_daily_limit"
    internal_error = "internal_error"
    ai_provider_error = "ai_provider_error"
    ai_unavailable = "ai_unavailable"
    not_ready = "not_ready"


class Error(BaseModel):
    model_config = ConfigDict(
        extra="ignore",
    )
    path: str
    message: str


class Problem(BaseModel):
    """
    RFC 9457 problem details
    """

    model_config = ConfigDict(
        extra="ignore",
    )
    type: str
    title: str
    status: Annotated[int, Field(ge=-9007199254740991, le=9007199254740991)]
    code: Code
    detail: str
    request_id: Annotated[str | None, Field(alias="requestId")] = None
    errors: list[Error] | None = None
    retry_after_seconds: Annotated[
        int | None, Field(alias="retryAfterSeconds", ge=-9007199254740991, le=9007199254740991)
    ] = None


class SalaryMin(RootModel[int]):
    root: Annotated[int, Field(ge=-9007199254740991, le=9007199254740991)]


class SalaryMax(RootModel[int]):
    root: Annotated[int, Field(ge=-9007199254740991, le=9007199254740991)]


class ApplicationSummary(BaseModel):
    """
    Application without long text fields
    """

    model_config = ConfigDict(
        extra="ignore",
    )
    id: UUID
    company: str
    role: str
    posting_url: Annotated[str | None, Field(alias="postingUrl")]
    location: str | None
    work_mode: Annotated[WorkMode | None, Field(alias="workMode")]
    salary_min: Annotated[SalaryMin | None, Field(alias="salaryMin")]
    salary_max: Annotated[SalaryMax | None, Field(alias="salaryMax")]
    salary_currency: Annotated[str, Field(alias="salaryCurrency")]
    source: Source | None
    stage: Stage
    applied_on: Annotated[str | None, Field(alias="appliedOn")]
    created_at: Annotated[str, Field(alias="createdAt")]
    updated_at: Annotated[str, Field(alias="updatedAt")]


class Application(BaseModel):
    model_config = ConfigDict(
        extra="ignore",
    )
    id: UUID
    company: str
    role: str
    posting_url: Annotated[str | None, Field(alias="postingUrl")]
    location: str | None
    work_mode: Annotated[WorkMode | None, Field(alias="workMode")]
    salary_min: Annotated[SalaryMin | None, Field(alias="salaryMin")]
    salary_max: Annotated[SalaryMax | None, Field(alias="salaryMax")]
    salary_currency: Annotated[str, Field(alias="salaryCurrency")]
    source: Source | None
    stage: Stage
    applied_on: Annotated[str | None, Field(alias="appliedOn")]
    created_at: Annotated[str, Field(alias="createdAt")]
    updated_at: Annotated[str, Field(alias="updatedAt")]
    job_description: Annotated[str | None, Field(alias="jobDescription")]
    notes: str | None


class StageEvent(BaseModel):
    model_config = ConfigDict(
        extra="ignore",
    )
    id: UUID
    from_stage: Annotated[Stage | None, Field(alias="fromStage")]
    to_stage: Annotated[Stage, Field(alias="toStage")]
    note: str | None
    occurred_at: Annotated[str, Field(alias="occurredAt")]


class Application1(BaseModel):
    model_config = ConfigDict(
        extra="ignore",
    )
    company: str
    role: str


class Reminder(BaseModel):
    model_config = ConfigDict(
        extra="ignore",
    )
    id: UUID
    application_id: Annotated[UUID, Field(alias="applicationId")]
    application: Application1
    title: str
    due_on: Annotated[str, Field(alias="dueOn")]
    completed_at: Annotated[str | None, Field(alias="completedAt")]
    is_auto: Annotated[bool, Field(alias="isAuto")]
    created_at: Annotated[str, Field(alias="createdAt")]


class ReminderList(BaseModel):
    model_config = ConfigDict(
        extra="ignore",
    )
    today: Annotated[str, Field(description="Today's date in the user's time zone")]
    overdue: list[Reminder]
    due_today: Annotated[list[Reminder], Field(alias="dueToday")]
    upcoming: list[Reminder]
    completed: Annotated[list[Reminder], Field(description="Empty unless includeCompleted=true")]


class Totals(BaseModel):
    model_config = ConfigDict(
        extra="ignore",
    )
    all: Annotated[int, Field(ge=-9007199254740991, le=9007199254740991)]
    submitted: Annotated[int, Field(ge=-9007199254740991, le=9007199254740991)]
    responded: Annotated[int, Field(ge=-9007199254740991, le=9007199254740991)]
    offers: Annotated[int, Field(ge=-9007199254740991, le=9007199254740991)]


class ByStage(BaseModel):
    model_config = ConfigDict(
        extra="ignore",
    )
    wishlist: Annotated[int, Field(ge=-9007199254740991, le=9007199254740991)]
    applied: Annotated[int, Field(ge=-9007199254740991, le=9007199254740991)]
    screening: Annotated[int, Field(ge=-9007199254740991, le=9007199254740991)]
    interviewing: Annotated[int, Field(ge=-9007199254740991, le=9007199254740991)]
    offer: Annotated[int, Field(ge=-9007199254740991, le=9007199254740991)]
    accepted: Annotated[int, Field(ge=-9007199254740991, le=9007199254740991)]
    rejected: Annotated[int, Field(ge=-9007199254740991, le=9007199254740991)]
    withdrawn: Annotated[int, Field(ge=-9007199254740991, le=9007199254740991)]


class ResponseRate(RootModel[float]):
    root: Annotated[
        float,
        Field(description="Share of submitted applications that reached screening or later", ge=0.0, le=1.0),
    ]


class OfferRate(RootModel[float]):
    root: Annotated[
        float, Field(description="Share of submitted applications that reached an offer", ge=0.0, le=1.0)
    ]


class WeeklyItem(BaseModel):
    model_config = ConfigDict(
        extra="ignore",
    )
    week_start: Annotated[str, Field(alias="weekStart")]
    count: Annotated[int, Field(ge=-9007199254740991, le=9007199254740991)]


class ResponseRate1(RootModel[float]):
    root: Annotated[float, Field(ge=0.0, le=1.0)]


class BySourceItem(BaseModel):
    model_config = ConfigDict(
        extra="ignore",
    )
    source: Source | Literal["unknown"]
    submitted: Annotated[int, Field(ge=-9007199254740991, le=9007199254740991)]
    responded: Annotated[int, Field(ge=-9007199254740991, le=9007199254740991)]
    response_rate: Annotated[ResponseRate1 | None, Field(alias="responseRate")]


class Stats(BaseModel):
    """
    Null rates mean there is not enough data (no submitted applications).
    """

    model_config = ConfigDict(
        extra="ignore",
    )
    totals: Totals
    by_stage: Annotated[ByStage, Field(alias="byStage")]
    response_rate: Annotated[
        ResponseRate | None,
        Field(
            alias="responseRate",
            description="Share of submitted applications that reached screening or later",
        ),
    ]
    offer_rate: Annotated[
        OfferRate | None,
        Field(alias="offerRate", description="Share of submitted applications that reached an offer"),
    ]
    avg_days_to_first_response: Annotated[float | None, Field(alias="avgDaysToFirstResponse")]
    weekly: Annotated[list[WeeklyItem], Field(description="Submissions per ISO week, 12 weeks, oldest first")]
    by_source: Annotated[list[BySourceItem], Field(alias="bySource")]


class FieldModel(StrEnum):
    job_description = "job_description"
    notes = "notes"


class MatchedByEnum(StrEnum):
    keyword = "keyword"
    semantic = "semantic"


class SearchPassage(BaseModel):
    model_config = ConfigDict(
        extra="ignore",
    )
    field: FieldModel
    start: Annotated[
        int,
        Field(
            description="Inclusive offset into the source text, in UTF-16 code units",
            ge=-9007199254740991,
            le=9007199254740991,
        ),
    ]
    end: Annotated[
        int,
        Field(
            description="Exclusive offset, in UTF-16 code units", ge=-9007199254740991, le=9007199254740991
        ),
    ]
    text: Annotated[str, Field(description="Exactly `source.slice(start, end)`, at most 300 characters")]
    matched_by: Annotated[list[MatchedByEnum], Field(alias="matchedBy")]


class SearchResult(BaseModel):
    model_config = ConfigDict(
        extra="ignore",
    )
    application_id: Annotated[UUID, Field(alias="applicationId")]
    company: str
    role: str
    stage: Stage
    score: float
    passages: Annotated[list[SearchPassage], Field(max_length=3)]


class Mode(StrEnum):
    keyword = "keyword"
    semantic = "semantic"


class SearchResponse(BaseModel):
    model_config = ConfigDict(
        extra="ignore",
    )
    query: str
    modes: Annotated[list[Mode], Field(description="Matchers that ran; keyword always runs")]
    semantic_skipped: Annotated[
        str | None,
        Field(
            alias="semanticSkipped",
            description="Why meaning-based matching was skipped, or null when it ran or is not configured",
        ),
    ]
    results: list[SearchResult]


class Scope(StrEnum):
    """
    `read`, or `write` which includes read
    """

    read = "read"
    write = "write"


class PersonalAccessToken(BaseModel):
    model_config = ConfigDict(
        extra="ignore",
    )
    id: UUID
    name: str
    prefix: Annotated[str, Field(description="First characters of the token, to tell tokens apart")]
    scope: Annotated[Scope, Field(description="`read`, or `write` which includes read")]
    created_at: Annotated[str, Field(alias="createdAt")]
    last_used_at: Annotated[
        str | None, Field(alias="lastUsedAt", description="Updated at most once per hour")
    ]
    expires_at: Annotated[str, Field(alias="expiresAt")]


class CreatedPersonalAccessToken(BaseModel):
    model_config = ConfigDict(
        extra="ignore",
    )
    id: UUID
    name: str
    prefix: Annotated[str, Field(description="First characters of the token, to tell tokens apart")]
    scope: Annotated[Scope, Field(description="`read`, or `write` which includes read")]
    created_at: Annotated[str, Field(alias="createdAt")]
    last_used_at: Annotated[
        str | None, Field(alias="lastUsedAt", description="Updated at most once per hour")
    ]
    expires_at: Annotated[str, Field(alias="expiresAt")]
    token: Annotated[
        str, Field(description="The full token. It is shown only in this response; store it now.")
    ]


class User(BaseModel):
    model_config = ConfigDict(
        extra="ignore",
    )
    id: UUID
    email: str
    name: str
    timezone: str
    is_demo: Annotated[bool, Field(alias="isDemo")]
    created_at: Annotated[str, Field(alias="createdAt")]


class AuthResponse(BaseModel):
    model_config = ConfigDict(
        extra="ignore",
    )
    user: User
    token: Annotated[str, Field(description="Session token; also set as the httpOnly `at_session` cookie")]


class Tailoring(BaseModel):
    model_config = ConfigDict(
        extra="ignore",
    )
    id: UUID
    application_id: Annotated[UUID, Field(alias="applicationId")]
    bullets: list[str]
    missing_keywords: Annotated[list[str], Field(alias="missingKeywords")]
    summary: str
    model: str
    created_at: Annotated[str, Field(alias="createdAt")]


class AiStatus(BaseModel):
    model_config = ConfigDict(
        extra="ignore",
    )
    available: bool
    reason: Annotated[str | None, Field(description="Why AI is unavailable, when it is")]
    model: str | None
    daily_limit: Annotated[int, Field(alias="dailyLimit", ge=-9007199254740991, le=9007199254740991)]
    used_today: Annotated[
        int,
        Field(
            alias="usedToday",
            description="Requests in the last rolling 24 hours",
            ge=-9007199254740991,
            le=9007199254740991,
        ),
    ]


class Resume(BaseModel):
    model_config = ConfigDict(
        extra="ignore",
    )
    text: str | None
