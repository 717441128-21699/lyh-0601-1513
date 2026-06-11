from __future__ import annotations

import threading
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
    CandidateProfile,
    CandidateRanking,
    ComparisonSummary,
    CrossJobCandidateResult,
    CrossJobComparisonResult,
    EvaluationHistoryEntry,
    FeedbackRecord,
    HRFeedback,
    JobFitItem,
    JobRequirement,
    MatchResult,
    ParsedResume,
    RankResult,
    RecommendationChange,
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
        self._input_jobs: dict[str, list[JobRequirement]] = {}
        self._match_results: dict[str, list[MatchResult]] = {}
        self._suspicion_reports: dict[str, list[SuspicionReport]] = {}
        self._feedbacks: dict[str, HRFeedback] = {}
        self._feedback_trail: dict[str, list[FeedbackRecord]] = {}
        self._profiles: dict[str, CandidateProfile] = {}
        self._cross_job_results: dict[str, CrossJobComparisonResult] = {}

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

    def create_multi_job_batch(
        self, resumes: list[ResumeInput], jobs: list[JobRequirement]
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
            total_candidates=len(resumes) * len(jobs),
            processed_candidates=0,
            created_at=now,
            updated_at=now,
            candidates=candidates_status,
        )
        self._input_resumes[batch_id] = resumes
        self._input_jobs[batch_id] = jobs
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

    def process_multi_job_batch_async(self, batch_id: str) -> None:
        thread = threading.Thread(target=self._process_multi_job_batch, args=(batch_id,), daemon=True)
        thread.start()

    def _update_profile(
        self, candidate_id: str, name: str, parsed: ParsedResume,
        batch_id: str, job: JobRequirement, ranking: CandidateRanking,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        profile = self._profiles.get(candidate_id)
        if profile is None:
            profile = CandidateProfile(
                candidate_id=candidate_id,
                name=name,
                latest_resume=parsed,
                total_evaluations=1,
                first_evaluated_at=now,
                last_evaluated_at=now,
            )
            self._profiles[candidate_id] = profile
        else:
            profile.latest_resume = parsed
            profile.name = name
            profile.last_evaluated_at = now
            profile.total_evaluations += 1

            prev_entries = [e for e in profile.evaluation_history if e.job_id == job.job_id]
            if prev_entries:
                prev = prev_entries[-1]
                if prev.recommendation != ranking.recommendation:
                    profile.recommendation_changes.append(
                        RecommendationChange(
                            from_level=prev.recommendation,
                            to_level=ranking.recommendation,
                            batch_id=batch_id,
                            job_id=job.job_id,
                            changed_at=now,
                        )
                    )

        profile.evaluation_history.append(
            EvaluationHistoryEntry(
                batch_id=batch_id,
                job_id=job.job_id,
                job_title=job.title,
                overall_score=ranking.overall_score,
                recommendation=ranking.recommendation,
                evaluated_at=now,
            )
        )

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

            for ranking in rank_result.rankings:
                parsed = next((p for p in parsed_resumes if p.candidate_id == ranking.candidate_id), None)
                if parsed:
                    self._update_profile(ranking.candidate_id, ranking.name, parsed, batch_id, job, ranking)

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

    def _process_multi_job_batch(self, batch_id: str) -> None:
        try:
            resumes = self._input_resumes.get(batch_id, [])
            jobs = self._input_jobs.get(batch_id, [])
            if not jobs:
                raise ValueError("No jobs provided")

            self._update_batch_status(batch_id, BatchStatus.PROCESSING)

            parsed_resumes: list[ParsedResume] = []
            for r in resumes:
                try:
                    self._update_candidate_status(batch_id, r.candidate_id, CandidateProcessStatus.PARSING)
                    parsed = parse_resume(r)
                    parsed_resumes.append(parsed)
                except Exception as e:
                    self._update_candidate_status(batch_id, r.candidate_id, CandidateProcessStatus.FAILED, str(e))

            self._resumes.update({r.candidate_id: r for r in parsed_resumes})

            results: list[CrossJobCandidateResult] = []
            processed_count = 0

            for pr in parsed_resumes:
                job_fits: list[JobFitItem] = []
                for job in jobs:
                    try:
                        match = calculate_match(pr, job)
                        suspicion = detect_suspicions(pr)
                        rank = rank_candidates([pr], [match], [suspicion], job.job_id, batch_id)
                        ranking = rank.rankings[0] if rank.rankings else None

                        reason = self._build_recommendation_reason(match, suspicion)

                        job_fits.append(
                            JobFitItem(
                                job_id=job.job_id,
                                job_title=job.title,
                                overall_score=ranking.overall_score if ranking else 0.0,
                                recommendation=ranking.recommendation if ranking else RecommendationLevel.NOT_RECOMMEND,
                                recommendation_reason=reason,
                            )
                        )
                        self._update_profile(
                            pr.candidate_id, pr.name, pr, batch_id, job,
                            ranking if ranking else CandidateRanking(
                                candidate_id=pr.candidate_id, name=pr.name,
                                overall_score=0, recommendation=RecommendationLevel.NOT_RECOMMEND
                            )
                        )
                        processed_count += 1
                    except Exception:
                        processed_count += 1

                job_fits.sort(key=lambda j: j.overall_score, reverse=True)
                best = job_fits[0] if job_fits else None

                gap_desc = ""
                if len(job_fits) >= 2:
                    gap = job_fits[0].overall_score - job_fits[1].overall_score
                    if gap < 5:
                        gap_desc = f"与次优岗位({job_fits[1].job_title})分差仅{gap:.1f}分，可考虑多岗位面试"
                    elif gap < 15:
                        gap_desc = f"领先次优岗位({job_fits[1].job_title}){gap:.1f}分"
                    else:
                        gap_desc = f"大幅领先次优岗位({job_fits[1].job_title}){gap:.1f}分，匹配方向明确"

                self._update_candidate_status(batch_id, pr.candidate_id, CandidateProcessStatus.COMPLETED)
                results.append(
                    CrossJobCandidateResult(
                        candidate_id=pr.candidate_id,
                        name=pr.name,
                        best_job_id=best.job_id if best else "",
                        best_job_title=best.job_title if best else "",
                        best_score=best.overall_score if best else 0.0,
                        job_fits=job_fits,
                        score_gap_description=gap_desc,
                    )
                )

            cross_result = CrossJobComparisonResult(batch_id=batch_id, results=results)
            self._cross_job_results[batch_id] = cross_result

            self._update_batch_status(batch_id, BatchStatus.COMPLETED, processed_count)
        except Exception as e:
            batch = self._batches.get(batch_id)
            if batch:
                batch.status = BatchStatus.COMPLETED
                batch.updated_at = datetime.now(timezone.utc).isoformat()

    def _build_recommendation_reason(self, match: MatchResult, suspicion: SuspicionReport) -> str:
        parts: list[str] = []
        if match.skill_score >= 70:
            parts.append(f"技能匹配度{match.skill_score:.0f}%")
        if match.experience_score >= 70:
            parts.append(f"经验匹配度{match.experience_score:.0f}%")
        if match.education_score >= 70:
            parts.append(f"学历匹配度{match.education_score:.0f}%")
        missing_required = [c for c in match.missing_conditions if c.category == "必备技能"]
        if missing_required:
            parts.append(f"缺{len(missing_required)}项必备技能")
        if suspicion.suspicions:
            parts.append(f"有{len(suspicion.suspicions)}项疑点")
        return "；".join(parts) if parts else "综合评估"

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

    def get_cross_job_result(self, batch_id: str) -> CrossJobComparisonResult | None:
        return self._cross_job_results.get(batch_id)

    def get_candidate_profile(self, candidate_id: str) -> CandidateProfile | None:
        return self._profiles.get(candidate_id)

    def submit_feedback(self, feedback: HRFeedback) -> None:
        key = f"{feedback.batch_id}_{feedback.candidate_id}_{feedback.job_id}"
        now = datetime.now(timezone.utc).isoformat()

        rank_result = self._rank_results.get(feedback.batch_id)
        before_score: float | None = None
        before_recommendation: RecommendationLevel | None = None
        if rank_result:
            for ranking in rank_result.rankings:
                if ranking.candidate_id == feedback.candidate_id:
                    before_score = ranking.overall_score
                    before_recommendation = ranking.recommendation
                    break

        trail_key = f"{feedback.batch_id}_{feedback.candidate_id}_{feedback.job_id}"
        if trail_key not in self._feedback_trail:
            self._feedback_trail[trail_key] = []

        record = FeedbackRecord(
            batch_id=feedback.batch_id,
            candidate_id=feedback.candidate_id,
            job_id=feedback.job_id,
            adjusted_recommendation=feedback.adjusted_recommendation,
            adjusted_score=feedback.adjusted_score,
            comment=feedback.comment,
            reviewer=feedback.reviewer,
            created_at=now,
            before_score=before_score,
            before_recommendation=before_recommendation,
        )
        self._feedback_trail[trail_key].append(record)

        self._feedbacks[key] = feedback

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
        all_records: list[FeedbackRecord] = []
        for trail_key, trail in self._feedback_trail.items():
            if trail_key.startswith(f"{batch_id}_") and trail_key.endswith(f"_{job_id}"):
                all_records.extend(trail)
        return BatchFeedbackRecords(
            batch_id=batch_id,
            job_id=job_id,
            feedbacks=all_records,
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
