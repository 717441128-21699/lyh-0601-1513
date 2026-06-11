from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class EducationLevel(str, Enum):
    HIGH_SCHOOL = "高中"
    COLLEGE = "大专"
    BACHELOR = "本科"
    MASTER = "硕士"
    DOCTOR = "博士"


class WorkExperience(BaseModel):
    company: str
    position: str
    start_date: date
    end_date: Optional[date] = None
    description: str = ""


class ProjectExperience(BaseModel):
    name: str
    role: str
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    description: str = ""
    technologies: list[str] = Field(default_factory=list)


class EducationInfo(BaseModel):
    school: str
    major: str
    level: EducationLevel
    start_date: Optional[date] = None
    end_date: Optional[date] = None


class ResumeInput(BaseModel):
    candidate_id: str
    name: str
    raw_text: str
    work_experiences: list[WorkExperience] = Field(default_factory=list)
    project_experiences: list[ProjectExperience] = Field(default_factory=list)
    education: list[EducationInfo] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)


class ParsedResume(BaseModel):
    candidate_id: str
    name: str
    raw_text: str = ""
    total_work_years: float = 0.0
    skills: list[str] = Field(default_factory=list)
    work_experiences: list[WorkExperience] = Field(default_factory=list)
    project_experiences: list[ProjectExperience] = Field(default_factory=list)
    education: list[EducationInfo] = Field(default_factory=list)
    highest_education: Optional[EducationLevel] = None


class JobRequirement(BaseModel):
    job_id: str
    title: str
    min_work_years: float = 0.0
    required_skills: list[str] = Field(default_factory=list)
    preferred_skills: list[str] = Field(default_factory=list)
    min_education_level: Optional[EducationLevel] = None
    required_major: Optional[str] = None
    description: str = ""
    min_score_threshold: float = 0.0
    priority: int = 0


class SkillMatch(BaseModel):
    skill: str
    matched: bool
    is_required: bool = True


class MissingCondition(BaseModel):
    category: str
    detail: str


class MatchResult(BaseModel):
    candidate_id: str
    job_id: str
    overall_score: float = Field(ge=0, le=100)
    skill_score: float = Field(ge=0, le=100)
    experience_score: float = Field(ge=0, le=100)
    education_score: float = Field(ge=0, le=100)
    skill_matches: list[SkillMatch] = Field(default_factory=list)
    missing_conditions: list[MissingCondition] = Field(default_factory=list)


class RecommendationLevel(str, Enum):
    STRONGLY_RECOMMEND = "A"
    RECOMMEND = "B"
    CONSIDER = "C"
    NOT_RECOMMEND = "D"


class ReviewStatus(str, Enum):
    PENDING_REVIEW = "pending_review"
    REVIEWED = "reviewed"
    REJECTED = "rejected"


class ReviewAction(str, Enum):
    SUBMIT = "submit"
    APPROVE = "approve"
    REJECT = "reject"


class SuspicionType(str, Enum):
    FREQUENT_JOB_HOPPING = "频繁跳槽"
    TIME_GAP = "时间空档"
    EXAGGERATION = "夸大表述"
    CONTRADICTION = "前后矛盾"


class SuspicionItem(BaseModel):
    suspicion_type: SuspicionType
    description: str
    severity: str = "medium"
    related_period: str = ""


class InterviewFocusPoint(BaseModel):
    topic: str
    reason: str
    suggested_questions: list[str] = Field(default_factory=list)


class SuspicionReport(BaseModel):
    candidate_id: str
    suspicions: list[SuspicionItem] = Field(default_factory=list)
    interview_focus_points: list[InterviewFocusPoint] = Field(default_factory=list)


class CandidateRanking(BaseModel):
    candidate_id: str
    name: str
    overall_score: float
    recommendation: RecommendationLevel
    match_result: Optional[MatchResult] = None
    suspicion_report: Optional[SuspicionReport] = None


class RankResult(BaseModel):
    job_id: str
    batch_id: str
    rankings: list[CandidateRanking]


class BatchStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"


class BatchProgress(BaseModel):
    batch_id: str
    status: BatchStatus
    total_candidates: int = 0
    processed_candidates: int = 0
    created_at: str = ""
    updated_at: str = ""


class HRFeedback(BaseModel):
    batch_id: str
    candidate_id: str
    job_id: str
    adjusted_recommendation: Optional[RecommendationLevel] = None
    adjusted_score: Optional[float] = None
    comment: str = ""
    reviewer: str = ""
    status: ReviewStatus = ReviewStatus.PENDING_REVIEW


class CandidateComparisonItem(BaseModel):
    candidate_id: str
    name: str
    overall_score: float
    recommendation: RecommendationLevel
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)


class ComparisonSummary(BaseModel):
    job_id: str
    batch_id: str
    candidates: list[CandidateComparisonItem]


class CandidateProcessStatus(str, Enum):
    PENDING = "pending"
    PARSING = "parsing"
    MATCHING = "matching"
    SCREENING = "screening"
    COMPLETED = "completed"
    FAILED = "failed"


class CandidateBatchStatus(BaseModel):
    candidate_id: str
    name: str
    status: CandidateProcessStatus = CandidateProcessStatus.PENDING
    error: str = ""


class BatchProgressDetail(BatchProgress):
    candidates: list[CandidateBatchStatus] = Field(default_factory=list)


class FeedbackRecord(HRFeedback):
    created_at: str = ""
    before_score: Optional[float] = None
    before_recommendation: Optional[RecommendationLevel] = None


class BatchFeedbackRecords(BaseModel):
    batch_id: str
    job_id: str
    feedbacks: list[FeedbackRecord] = Field(default_factory=list)


class EvaluationHistoryEntry(BaseModel):
    batch_id: str
    job_id: str
    job_title: str = ""
    overall_score: float = 0.0
    recommendation: RecommendationLevel = RecommendationLevel.CONSIDER
    evaluated_at: str = ""


class RecommendationChange(BaseModel):
    from_level: RecommendationLevel
    to_level: RecommendationLevel
    batch_id: str
    job_id: str
    changed_at: str = ""


class CandidateProfile(BaseModel):
    candidate_id: str
    name: str
    latest_resume: Optional[ParsedResume] = None
    evaluation_history: list[EvaluationHistoryEntry] = Field(default_factory=list)
    recommendation_changes: list[RecommendationChange] = Field(default_factory=list)
    total_evaluations: int = 0
    first_evaluated_at: str = ""
    last_evaluated_at: str = ""


class CrossJobComparisonRequest(BaseModel):
    resumes: list[ResumeInput]
    jobs: list[JobRequirement]


class CrossJobComparisonResult(BaseModel):
    batch_id: str
    results: list[CrossJobCandidateResult]


class CandidateSearchRequest(BaseModel):
    skills: list[str] = Field(default_factory=list)
    min_education: Optional[EducationLevel] = None
    recommendation_levels: list[RecommendationLevel] = Field(default_factory=list)
    evaluated_after: str = ""
    evaluated_before: str = ""
    name_keyword: str = ""


class CandidateSearchResultItem(BaseModel):
    candidate_id: str
    name: str
    skills: list[str] = Field(default_factory=list)
    highest_education: Optional[EducationLevel] = None
    total_work_years: float = 0.0
    latest_recommendation: Optional[RecommendationLevel] = None
    latest_best_job_title: str = ""
    highest_score: float = 0.0
    total_evaluations: int = 0
    last_evaluated_at: str = ""


class CandidateSearchResult(BaseModel):
    total: int = 0
    items: list[CandidateSearchResultItem] = Field(default_factory=list)


class ReviewRecord(BaseModel):
    batch_id: str
    candidate_id: str
    job_id: str
    action: ReviewAction
    status: ReviewStatus
    reviewer: str = ""
    comment: str = ""
    adjusted_score: Optional[float] = None
    adjusted_recommendation: Optional[RecommendationLevel] = None
    created_at: str = ""


class BatchReviewSummary(BaseModel):
    batch_id: str
    job_id: str
    pending_review: list[CandidateRanking] = Field(default_factory=list)
    reviewed: list[CandidateRanking] = Field(default_factory=list)
    rejected: list[CandidateRanking] = Field(default_factory=list)
    review_records: list[ReviewRecord] = Field(default_factory=list)


class JobFitItem(BaseModel):
    job_id: str
    job_title: str = ""
    overall_score: float = 0.0
    recommendation: RecommendationLevel = RecommendationLevel.CONSIDER
    recommendation_reason: str = ""
    eliminated: bool = False
    elimination_reason: str = ""


class CrossJobCandidateResult(BaseModel):
    candidate_id: str
    name: str
    best_job_id: str = ""
    best_job_title: str = ""
    best_score: float = 0.0
    job_fits: list[JobFitItem] = Field(default_factory=list)
    score_gap_description: str = ""
    eliminated_from_all: bool = False
    elimination_summary: str = ""
