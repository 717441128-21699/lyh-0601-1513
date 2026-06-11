from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import datetime, timezone

from app.models.schemas import (
    BatchFeedbackRecords,
    BatchProgress,
    BatchProgressDetail,
    BatchReviewSummary,
    BatchStatus,
    CandidateBatchStatus,
    CandidateComparisonItem,
    CandidateProcessStatus,
    CandidateProfile,
    CandidateRanking,
    CandidateSearchRequest,
    CandidateSearchResult,
    CandidateSearchResultItem,
    ComparisonSummary,
    CrossJobCandidateResult,
    CrossJobComparisonResult,
    EducationLevel,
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
    ReviewAction,
    ReviewRecord,
    ReviewStatus,
    ResumeInput,
    SuspicionReport,
)
from app.services.job_matcher import calculate_match
from app.services.ranker import rank_candidates
from app.services.resume_parser import parse_resume
from app.services.suspicion_detector import detect_suspicions

_DATA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "data", "candidate_store.json")
_EDUCATION_LEVEL_ORDER: list[EducationLevel] = [
    EducationLevel.HIGH_SCHOOL,
    EducationLevel.COLLEGE,
    EducationLevel.BACHELOR,
    EducationLevel.MASTER,
    EducationLevel.DOCTOR,
]


def _education_level_index(level: EducationLevel | None) -> int:
    if level is None:
        return -1
    try:
        return _EDUCATION_LEVEL_ORDER.index(level)
    except ValueError:
        return -1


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
        self._review_records: list[ReviewRecord] = []
        self._candidate_review_status: dict[str, ReviewStatus] = {}
        self._load()

    @classmethod
    def get_instance(cls) -> BatchService:
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    def _data_path(self) -> str:
        project_root = os.path.abspath(os.path.join(
            os.path.dirname(__file__), "..", ".."
        ))
        data_dir = os.path.join(project_root, "data")
        os.makedirs(data_dir, exist_ok=True)
        return os.path.join(data_dir, "candidate_store.json")

    def _serialize(self) -> dict:
        return {
            "profiles": {
                cid: self._profile_to_dict(p)
                for cid, p in self._profiles.items()
            },
            "feedbacks": {
                k: f.model_dump(mode='json') for k, f in self._feedbacks.items()
            },
            "feedback_trail": {
                k: [fr.model_dump(mode='json') for fr in v]
                for k, v in self._feedback_trail.items()
            },
            "review_records": [r.model_dump(mode='json') for r in self._review_records],
            "candidate_review_status": {
                k: v.value for k, v in self._candidate_review_status.items()
            },
            "resumes": {
                cid: r.model_dump(mode='json') for cid, r in self._resumes.items()
            },
        }

    def _profile_to_dict(self, p: CandidateProfile) -> dict:
        d = p.model_dump(mode='json')
        return d

    def _deserialize(self, data: dict) -> None:
        profiles = data.get("profiles", {})
        for cid, pd in profiles.items():
            try:
                self._profiles[cid] = CandidateProfile(**pd)
            except Exception:
                pass

        feedbacks = data.get("feedbacks", {})
        for k, fd in feedbacks.items():
            try:
                self._feedbacks[k] = HRFeedback(**fd)
            except Exception:
                pass

        feedback_trail = data.get("feedback_trail", {})
        for k, records in feedback_trail.items():
            try:
                self._feedback_trail[k] = [FeedbackRecord(**r) for r in records]
            except Exception:
                pass

        review_records = data.get("review_records", [])
        for rd in review_records:
            try:
                self._review_records.append(ReviewRecord(**rd))
            except Exception:
                pass

        crs = data.get("candidate_review_status", {})
        for k, v in crs.items():
            try:
                self._candidate_review_status[k] = ReviewStatus(v)
            except Exception:
                pass

        resumes = data.get("resumes", {})
        for cid, rd in resumes.items():
            try:
                self._resumes[cid] = ParsedResume(**rd)
            except Exception:
                pass

    def _save(self) -> None:
        try:
            with open(self._data_path(), "w", encoding="utf-8") as f:
                json.dump(self._serialize(), f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"[WARN] Failed to save candidate store: {e}")

    def _load(self) -> None:
        try:
            path = self._data_path()
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    self._deserialize(data)
        except Exception as e:
            print(f"[WARN] Failed to load candidate store: {e}")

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
        self._save()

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
                status_key = f"{batch_id}_{ranking.candidate_id}_{job.job_id}"
                self._candidate_review_status[status_key] = ReviewStatus.PENDING_REVIEW
            self._save()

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

            sorted_jobs = sorted(jobs, key=lambda j: (j.priority, j.job_id), reverse=True)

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
                for job in sorted_jobs:
                    try:
                        match = calculate_match(pr, job)
                        suspicion = detect_suspicions(pr)
                        rank = rank_candidates([pr], [match], [suspicion], job.job_id, batch_id)
                        ranking = rank.rankings[0] if rank.rankings else None

                        eliminated = False
                        elimination_reason = ""
                        if job.min_score_threshold > 0 and match.overall_score < job.min_score_threshold:
                            eliminated = True
                            elimination_reason = (
                                f"综合评分{match.overall_score:.1f}低于岗位淘汰线{job.min_score_threshold}"
                            )

                        reason = self._build_recommendation_reason(match, suspicion)
                        if eliminated and elimination_reason:
                            if reason:
                                reason = reason + "；" + elimination_reason
                            else:
                                reason = elimination_reason

                        job_fits.append(
                            JobFitItem(
                                job_id=job.job_id,
                                job_title=job.title,
                                overall_score=ranking.overall_score if ranking else 0.0,
                                recommendation=ranking.recommendation if ranking else RecommendationLevel.NOT_RECOMMEND,
                                recommendation_reason=reason,
                                eliminated=eliminated,
                                elimination_reason=elimination_reason,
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

                valid_jobs = [jf for jf in job_fits if not jf.eliminated]
                all_eliminated = len(valid_jobs) == 0

                if valid_jobs:
                    valid_jobs.sort(key=lambda j: j.overall_score, reverse=True)
                    best = valid_jobs[0]
                else:
                    job_fits.sort(key=lambda j: j.overall_score, reverse=True)
                    best = job_fits[0] if job_fits else None

                gap_desc = ""
                if not all_eliminated and len(valid_jobs) >= 2:
                    gap = valid_jobs[0].overall_score - valid_jobs[1].overall_score
                    if gap < 5:
                        gap_desc = f"与次优岗位({valid_jobs[1].job_title})分差仅{gap:.1f}分，可考虑多岗位面试"
                    elif gap < 15:
                        gap_desc = f"领先次优岗位({valid_jobs[1].job_title}){gap:.1f}分"
                    else:
                        gap_desc = f"大幅领先次优岗位({valid_jobs[1].job_title}){gap:.1f}分，匹配方向明确"

                elimination_summary = ""
                if all_eliminated:
                    reasons = [jf.elimination_reason for jf in job_fits if jf.elimination_reason]
                    elimination_summary = "；".join(reasons) if reasons else "所有岗位评分均低于淘汰线"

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
                        eliminated_from_all=all_eliminated,
                        elimination_summary=elimination_summary,
                    )
                )

            cross_result = CrossJobComparisonResult(batch_id=batch_id, results=results)
            self._cross_job_results[batch_id] = cross_result
            self._save()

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

    def _get_latest_feedback_for_candidate(self, candidate_id: str) -> HRFeedback | None:
        for key, fb in self._feedbacks.items():
            if key.endswith(f"_{candidate_id}") or key.startswith(f"{candidate_id}_"):
                continue
            if f"_{candidate_id}_" in key:
                return fb
        return None

    def search_candidates(self, request: CandidateSearchRequest) -> CandidateSearchResult:
        items: list[CandidateSearchResultItem] = []
        for profile in self._profiles.values():
            resume = self._resumes.get(profile.candidate_id)
            if not resume:
                continue

            if request.name_keyword and request.name_keyword not in profile.name:
                continue

            if request.min_education:
                edu_idx = _education_level_index(resume.highest_education)
                req_idx = _education_level_index(request.min_education)
                if edu_idx < req_idx:
                    continue

            latest_ai_rec = profile.evaluation_history[-1].recommendation if profile.evaluation_history else None
            latest_ai_score = profile.evaluation_history[-1].overall_score if profile.evaluation_history else 0.0

            latest_rec = latest_ai_rec
            latest_score = latest_ai_score

            latest_feedback = None
            for key, fb in self._feedbacks.items():
                if f"_{profile.candidate_id}_" in key:
                    if fb.adjusted_recommendation is not None:
                        latest_rec = fb.adjusted_recommendation
                    if fb.adjusted_score is not None:
                        latest_score = fb.adjusted_score
                    latest_feedback = fb
                    break

            if request.recommendation_levels:
                if latest_rec and latest_rec not in request.recommendation_levels:
                    continue

            if request.skills:
                resume_skills_lower = {s.lower() for s in resume.skills}
                if not all(s.lower() in resume_skills_lower for s in request.skills):
                    continue

            if request.evaluated_after and profile.last_evaluated_at < request.evaluated_after:
                continue
            if request.evaluated_before and profile.last_evaluated_at > request.evaluated_before:
                continue

            latest_best_job_title = ""
            highest_score = 0.0
            if profile.evaluation_history:
                all_scores = [e.overall_score for e in profile.evaluation_history]
                for key, fb in self._feedbacks.items():
                    if f"_{profile.candidate_id}_" in key and fb.adjusted_score is not None:
                        all_scores.append(fb.adjusted_score)
                highest_score = max(all_scores)
                latest = profile.evaluation_history[-1]
                latest_best_job_title = latest.job_title

            items.append(
                CandidateSearchResultItem(
                    candidate_id=profile.candidate_id,
                    name=profile.name,
                    skills=resume.skills,
                    highest_education=resume.highest_education,
                    total_work_years=resume.total_work_years,
                    latest_recommendation=latest_rec,
                    latest_best_job_title=latest_best_job_title,
                    highest_score=round(highest_score, 1),
                    total_evaluations=profile.total_evaluations,
                    last_evaluated_at=profile.last_evaluated_at,
                )
            )

        items.sort(key=lambda i: i.highest_score, reverse=True)
        return CandidateSearchResult(total=len(items), items=items)

    def get_batch_progress(self, batch_id: str) -> BatchProgress | None:
        return self._batches.get(batch_id)

    def get_batch_progress_detail(self, batch_id: str) -> BatchProgressDetail | None:
        return self._batches.get(batch_id)

    def store_rank_result(self, batch_id: str, result: RankResult) -> None:
        self._rank_results[batch_id] = result

    def store_resumes(self, resumes: list[ParsedResume]) -> None:
        for r in resumes:
            self._resumes[r.candidate_id] = r
        self._save()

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

    def submit_feedback(self, feedback: HRFeedback) -> ReviewRecord:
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

        trail_key = key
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

        action = ReviewAction.SUBMIT
        if feedback.status == ReviewStatus.REVIEWED:
            action = ReviewAction.APPROVE
        elif feedback.status == ReviewStatus.REJECTED:
            action = ReviewAction.REJECT

        review_record = ReviewRecord(
            batch_id=feedback.batch_id,
            candidate_id=feedback.candidate_id,
            job_id=feedback.job_id,
            action=action,
            status=feedback.status,
            reviewer=feedback.reviewer,
            comment=feedback.comment,
            adjusted_score=feedback.adjusted_score,
            adjusted_recommendation=feedback.adjusted_recommendation,
            created_at=now,
        )
        self._review_records.append(review_record)
        self._candidate_review_status[key] = feedback.status

        if rank_result:
            for ranking in rank_result.rankings:
                if ranking.candidate_id == feedback.candidate_id:
                    if feedback.adjusted_recommendation is not None:
                        ranking.recommendation = feedback.adjusted_recommendation
                    if feedback.adjusted_score is not None:
                        ranking.overall_score = feedback.adjusted_score
                    break

        self._save()
        return review_record

    def get_feedback(
        self, batch_id: str, candidate_id: str, job_id: str
    ) -> HRFeedback | None:
        key = f"{batch_id}_{candidate_id}_{job_id}"
        return self._feedbacks.get(key)

    def get_review_summary(self, batch_id: str, job_id: str) -> BatchReviewSummary | None:
        rank_result = self._rank_results.get(batch_id)
        if rank_result is None:
            return None

        pending: list[CandidateRanking] = []
        reviewed: list[CandidateRanking] = []
        rejected: list[CandidateRanking] = []
        for ranking in rank_result.rankings:
            key = f"{batch_id}_{ranking.candidate_id}_{job_id}"
            status = self._candidate_review_status.get(key, ReviewStatus.PENDING_REVIEW)
            if status == ReviewStatus.PENDING_REVIEW:
                pending.append(ranking)
            elif status == ReviewStatus.REVIEWED:
                reviewed.append(ranking)
            elif status == ReviewStatus.REJECTED:
                rejected.append(ranking)

        records = [
            r for r in self._review_records
            if r.batch_id == batch_id and r.job_id == job_id
        ]

        return BatchReviewSummary(
            batch_id=batch_id,
            job_id=job_id,
            pending_review=pending,
            reviewed=reviewed,
            rejected=rejected,
            review_records=records,
        )

    def get_batch_feedbacks(self, batch_id: str, job_id: str) -> BatchFeedbackRecords:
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
