from __future__ import annotations

import threading
import uuid
from datetime import datetime, timezone

from app.models.schemas import (
    BatchProgress,
    BatchStatus,
    CandidateComparisonItem,
    CandidateRanking,
    ComparisonSummary,
    HRFeedback,
    MatchResult,
    ParsedResume,
    RankResult,
    RecommendationLevel,
    SuspicionReport,
)


class FeedbackStore:
    _instance: FeedbackStore | None = None
    _lock = threading.Lock()

    def __init__(self) -> None:
        self._feedbacks: dict[str, HRFeedback] = {}
        self._batches: dict[str, BatchProgress] = {}
        self._rank_results: dict[str, RankResult] = {}
        self._resumes: dict[str, ParsedResume] = {}
        self._match_results: dict[str, list[MatchResult]] = {}
        self._suspicion_reports: dict[str, list[SuspicionReport]] = {}

    @classmethod
    def get_instance(cls) -> FeedbackStore:
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    def create_batch(self, total_candidates: int) -> str:
        batch_id = str(uuid.uuid4())[:8]
        now = datetime.now(timezone.utc).isoformat()
        self._batches[batch_id] = BatchProgress(
            batch_id=batch_id,
            status=BatchStatus.PENDING,
            total_candidates=total_candidates,
            processed_candidates=0,
            created_at=now,
            updated_at=now,
        )
        return batch_id

    def update_batch_progress(self, batch_id: str, processed: int) -> None:
        batch = self._batches.get(batch_id)
        if batch is None:
            return
        batch.processed_candidates = processed
        batch.updated_at = datetime.now(timezone.utc).isoformat()
        if processed >= batch.total_candidates:
            batch.status = BatchStatus.COMPLETED
        else:
            batch.status = BatchStatus.PROCESSING

    def get_batch_progress(self, batch_id: str) -> BatchProgress | None:
        return self._batches.get(batch_id)

    def store_rank_result(self, batch_id: str, result: RankResult) -> None:
        self._rank_results[batch_id] = result

    def store_resumes(self, resumes: list[ParsedResume]) -> None:
        for r in resumes:
            self._resumes[r.candidate_id] = r

    def store_match_results(self, batch_id: str, results: list[MatchResult]) -> None:
        self._match_results[batch_id] = results

    def store_suspicion_reports(self, batch_id: str, reports: list[SuspicionReport]) -> None:
        self._suspicion_reports[batch_id] = reports

    def submit_feedback(self, feedback: HRFeedback) -> None:
        key = f"{feedback.batch_id}_{feedback.candidate_id}_{feedback.job_id}"
        self._feedbacks[key] = feedback

        rank_result = self._rank_results.get(feedback.batch_id)
        if rank_result and feedback.adjusted_recommendation:
            for ranking in rank_result.rankings:
                if ranking.candidate_id == feedback.candidate_id:
                    ranking.recommendation = feedback.adjusted_recommendation
                    if feedback.adjusted_score is not None:
                        ranking.overall_score = feedback.adjusted_score
                    break

    def get_feedback(
        self, batch_id: str, candidate_id: str, job_id: str
    ) -> HRFeedback | None:
        key = f"{batch_id}_{candidate_id}_{job_id}"
        return self._feedbacks.get(key)

    def generate_comparison_summary(
        self, batch_id: str, job_id: str
    ) -> ComparisonSummary | None:
        rank_result = self._rank_results.get(batch_id)
        if rank_result is None:
            return None

        candidates: list[CandidateComparisonItem] = []
        for ranking in rank_result.rankings:
            if ranking.match_result and ranking.match_result.job_id != job_id:
                continue

            strengths: list[str] = []
            weaknesses: list[str] = []

            if ranking.match_result:
                if ranking.match_result.skill_score >= 80:
                    strengths.append(f"技能匹配度高({ranking.match_result.skill_score}分)")
                elif ranking.match_result.skill_score < 60:
                    weaknesses.append(f"技能匹配度低({ranking.match_result.skill_score}分)")

                if ranking.match_result.experience_score >= 80:
                    strengths.append(f"经验充足({ranking.match_result.experience_score}分)")
                elif ranking.match_result.experience_score < 60:
                    weaknesses.append(f"经验不足({ranking.match_result.experience_score}分)")

                if ranking.match_result.education_score >= 80:
                    strengths.append(f"学历达标({ranking.match_result.education_score}分)")
                elif ranking.match_result.education_score < 60:
                    weaknesses.append(f"学历不达标({ranking.match_result.education_score}分)")

                for mc in ranking.match_result.missing_conditions:
                    weaknesses.append(mc.detail)

            if ranking.suspicion_report and ranking.suspicion_report.suspicions:
                weaknesses.append(
                    f"存在{len(ranking.suspicion_report.suspicions)}项疑点需关注"
                )
            else:
                strengths.append("无明显疑点")

            candidates.append(
                CandidateComparisonItem(
                    candidate_id=ranking.candidate_id,
                    name=ranking.name,
                    overall_score=ranking.overall_score,
                    recommendation=ranking.recommendation,
                    strengths=strengths,
                    weaknesses=weaknesses,
                )
            )

        return ComparisonSummary(
            job_id=job_id,
            batch_id=batch_id,
            candidates=candidates,
        )
