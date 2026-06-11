from __future__ import annotations

import threading
import time
import uuid
from datetime import datetime, timezone

from app.models.schemas import (
    BatchFeedbackRecords,
    BatchProgress,
    BatchProgressDetail,
    BatchStatus,
    CandidateBatchStatus,
    CandidateComparisonItem,
    CandidateProcessStatus,
    CandidateRanking,
    ComparisonSummary,
    FeedbackRecord,
    HRFeedback,
    JobRequirement,
    MatchResult,
    ParsedResume,
    RankResult,
    RecommendationLevel,
    ResumeInput,
    SuspicionReport,
)
from app.services.job_matcher import calculate_match
from app.services.ranker import rank_candidates
from app.services.resume_parser import parse_resume
from app.services.suspicion_detector import detect_suspicions


class BatchService:
    _instance: BatchService | None = None
    _lock = threading.Lock()

    def __init__(self) -> None:
        self._batches: dict[str, BatchProgressDetail] = {}
        self._rank_results: dict[str, RankResult] = {}
        self._resumes: dict[str, ParsedResume] = {}
        self._input_resumes: dict[str, list[ResumeInput]] = {}
        self._input_job: dict[str, JobRequirement] = {}
        self._match_results: dict[str, list[MatchResult]] = {}
        self._suspicion_reports: dict[str, list[SuspicionReport]] = {}
        self._feedbacks: dict[str, HRFeedback] = {}
        self._feedback_list: dict[str, list[HRFeedback]] = {}

    @classmethod
    def get_instance(cls) -> BatchService:
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    def create_batch(
        self, resumes: list[ResumeInput], job: JobRequirement
    ) -> str:
        batch_id = str(uuid.uuid4())[:8]
        now = datetime.now(timezone.utc).isoformat()
        candidates_status = [
            CandidateBatchStatus(
                candidate_id=r.candidate_id,
                name=r.name,
                status=CandidateProcessStatus.PENDING,
            )
            for r in resumes
        ]
        self._batches[batch_id] = BatchProgressDetail(
            batch_id=batch_id,
            status=BatchStatus.PENDING,
            total_candidates=len(resumes),
            processed_candidates=0,
            created_at=now,
            updated_at=now,
            candidates=candidates_status,
        )
        self._input_resumes[batch_id] = resumes
        self._input_job[batch_id] = job
        return batch_id

    def _update_candidate_status(
        self, batch_id: str, candidate_id: str, status: CandidateProcessStatus, error: str = ""
    ) -> None:
        batch = self._batches.get(batch_id)
        if batch is None:
            return
        for c in batch.candidates:
            if c.candidate_id == candidate_id:
                c.status = status
                c.error = error
                break
        batch.updated_at = datetime.now(timezone.utc).isoformat()

    def _update_batch_status(self, batch_id: str, status: BatchStatus, processed: int | None = None) -> None:
        batch = self._batches.get(batch_id)
        if batch is None:
            return
        batch.status = status
        if processed is not None:
            batch.processed_candidates = processed
        batch.updated_at = datetime.now(timezone.utc).isoformat()

    def process_batch_async(self, batch_id: str) -> None:
        thread = threading.Thread(target=self._process_batch, args=(batch_id,), daemon=True)
        thread.start()

    def _process_batch(self, batch_id: str) -> None:
        try:
            resumes = self._input_resumes.get(batch_id, [])
            job = self._input_job.get(batch_id)
            if job is None:
                raise ValueError("Job requirement not found")

            self._update_batch_status(batch_id, BatchStatus.PROCESSING)

            parsed_resumes: list[ParsedResume] = []
            for r in resumes:
                try:
                    self._update_candidate_status(batch_id, r.candidate_id, CandidateProcessStatus.PARSING)
                    parsed = parse_resume(r)
                    parsed_resumes.append(parsed)
                    self._update_candidate_status(batch_id, r.candidate_id, CandidateProcessStatus.MATCHING)
                except Exception as e:
                    self._update_candidate_status(batch_id, r.candidate_id, CandidateProcessStatus.FAILED, str(e))

            self._resumes.update({r.candidate_id: r for r in parsed_resumes})

            match_results: list[MatchResult] = []
            for pr in parsed_resumes:
                try:
                    match = calculate_match(pr, job)
                    match_results.append(match)
                    self._update_candidate_status(batch_id, pr.candidate_id, CandidateProcessStatus.SCREENING)
                except Exception as e:
                    self._update_candidate_status(batch_id, pr.candidate_id, CandidateProcessStatus.FAILED, str(e))

            self._match_results[batch_id] = match_results

            suspicion_reports: list[SuspicionReport] = []
            for pr in parsed_resumes:
                try:
                    report = detect_suspicions(pr)
                    suspicion_reports.append(report)
                    self._update_candidate_status(batch_id, pr.candidate_id, CandidateProcessStatus.COMPLETED)
                except Exception as e:
                    self._update_candidate_status(batch_id, pr.candidate_id, CandidateProcessStatus.FAILED, str(e))

            self._suspicion_reports[batch_id] = suspicion_reports

            rank_result = rank_candidates(
                parsed_resumes, match_results, suspicion_reports, job.job_id, batch_id
            )
            self._rank_results[batch_id] = rank_result

            completed = sum(
                1 for c in self._batches[batch_id].candidates
                if c.status == CandidateProcessStatus.COMPLETED
            )
            self._update_batch_status(batch_id, BatchStatus.COMPLETED, completed)
        except Exception as e:
            batch = self._batches.get(batch_id)
            if batch:
                batch.status = BatchStatus.COMPLETED
                batch.updated_at = datetime.now(timezone.utc).isoformat()

    def get_batch_progress(self, batch_id: str) -> BatchProgress | None:
        return self._batches.get(batch_id)

    def get_batch_progress_detail(self, batch_id: str) -> BatchProgressDetail | None:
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

    def get_rank_result(self, batch_id: str) -> RankResult | None:
        return self._rank_results.get(batch_id)

    def submit_feedback(self, feedback: HRFeedback) -> None:
        key = f"{feedback.batch_id}_{feedback.candidate_id}_{feedback.job_id}"
        self._feedbacks[key] = feedback

        list_key = f"{feedback.batch_id}_{feedback.job_id}"
        if list_key not in self._feedback_list:
            self._feedback_list[list_key] = []
        existing_idx = None
        for i, f in enumerate(self._feedback_list[list_key]):
            if f.candidate_id == feedback.candidate_id:
                existing_idx = i
                break
        if existing_idx is not None:
            self._feedback_list[list_key][existing_idx] = feedback
        else:
            self._feedback_list[list_key].append(feedback)

        rank_result = self._rank_results.get(feedback.batch_id)
        if rank_result:
            for ranking in rank_result.rankings:
                if ranking.candidate_id == feedback.candidate_id:
                    if feedback.adjusted_recommendation is not None:
                        ranking.recommendation = feedback.adjusted_recommendation
                    if feedback.adjusted_score is not None:
                        ranking.overall_score = feedback.adjusted_score
                    break

    def get_feedback(
        self, batch_id: str, candidate_id: str, job_id: str
    ) -> HRFeedback | None:
        key = f"{batch_id}_{candidate_id}_{job_id}"
        return self._feedbacks.get(key)

    def get_batch_feedbacks(self, batch_id: str, job_id: str) -> BatchFeedbackRecords:
        list_key = f"{batch_id}_{job_id}"
        feedbacks = self._feedback_list.get(list_key, [])
        records = [
            FeedbackRecord(
                **f.model_dump(),
                created_at="",
            )
            for f in feedbacks
        ]
        return BatchFeedbackRecords(
            batch_id=batch_id,
            job_id=job_id,
            feedbacks=records,
        )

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

            feedback = self.get_feedback(batch_id, ranking.candidate_id, job_id)
            if feedback and feedback.comment:
                strengths.append(f"HR备注: {feedback.comment}")
            if feedback and feedback.reviewer:
                strengths.append(f"复核人: {feedback.reviewer}")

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
