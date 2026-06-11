from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.models.schemas import (
    JobRequirement,
    ParsedResume,
    RankResult,
    ResumeInput,
)
from app.services.feedback_service import FeedbackStore
from app.services.job_matcher import calculate_match
from app.services.ranker import rank_candidates
from app.services.resume_parser import parse_resume
from app.services.suspicion_detector import detect_suspicions

router = APIRouter(prefix="/api/v1/rank", tags=["候选人排序"])

store = FeedbackStore.get_instance()


class RankRequest(BaseModel):
    resumes: list[ResumeInput]
    job: JobRequirement


@router.post("", response_model=RankResult, summary="候选人排序")
def rank_endpoint(body: RankRequest) -> RankResult:
    if not body.resumes:
        raise HTTPException(status_code=400, detail="候选人列表不能为空")

    try:
        parsed_resumes: list[ParsedResume] = []
        for r in body.resumes:
            parsed = parse_resume(r)
            parsed_resumes.append(parsed)

        match_results = [calculate_match(pr, body.job) for pr in parsed_resumes]

        suspicion_reports = [detect_suspicions(pr) for pr in parsed_resumes]

        batch_id = store.create_batch(len(body.resumes))

        rank_result = rank_candidates(
            parsed_resumes, match_results, suspicion_reports, body.job.job_id, batch_id
        )

        store.store_resumes(parsed_resumes)
        store.store_match_results(batch_id, match_results)
        store.store_suspicion_reports(batch_id, suspicion_reports)
        store.store_rank_result(batch_id, rank_result)
        store.update_batch_progress(batch_id, len(body.resumes))

        return rank_result
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"排序处理失败: {str(e)}")
