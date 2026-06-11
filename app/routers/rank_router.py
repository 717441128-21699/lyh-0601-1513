from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.models.schemas import (
    BatchProgress,
    BatchProgressDetail,
    JobRequirement,
    ParsedResume,
    RankResult,
    ResumeInput,
)
from app.services.feedback_service import BatchService
from app.services.job_matcher import calculate_match
from app.services.ranker import rank_candidates
from app.services.resume_parser import parse_resume
from app.services.suspicion_detector import detect_suspicions

router = APIRouter(tags=["候选人排序与批次"])

service = BatchService.get_instance()


class RankRequest(BaseModel):
    resumes: list[ResumeInput]
    job: JobRequirement


class AsyncRankResponse(BaseModel):
    batch_id: str
    status: str
    message: str


@router.post("/api/v1/rank", response_model=RankResult, summary="候选人排序（同步）")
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

        batch_id = service.create_batch(body.resumes, body.job)

        rank_result = rank_candidates(
            parsed_resumes, match_results, suspicion_reports, body.job.job_id, batch_id
        )

        service.store_resumes(parsed_resumes)
        service.store_match_results(batch_id, match_results)
        service.store_suspicion_reports(batch_id, suspicion_reports)
        service.store_rank_result(batch_id, rank_result)

        return rank_result
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"排序处理失败: {str(e)}")


@router.post("/api/v1/batch/evaluate", response_model=AsyncRankResponse, summary="提交异步评估批次")
def batch_evaluate_endpoint(body: RankRequest) -> AsyncRankResponse:
    if not body.resumes:
        raise HTTPException(status_code=400, detail="候选人列表不能为空")

    try:
        batch_id = service.create_batch(body.resumes, body.job)
        service.process_batch_async(batch_id)
        return AsyncRankResponse(
            batch_id=batch_id,
            status="pending",
            message="批次已提交，正在后台处理",
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"批次创建失败: {str(e)}")


@router.get(
    "/api/v1/batch/{batch_id}/progress",
    response_model=BatchProgressDetail,
    summary="查询批次进度（含每个候选人状态）",
)
def batch_progress_endpoint(batch_id: str) -> BatchProgressDetail:
    progress = service.get_batch_progress_detail(batch_id)
    if progress is None:
        raise HTTPException(status_code=404, detail=f"批次 {batch_id} 不存在")
    return progress


@router.get(
    "/api/v1/batch/{batch_id}/rank",
    response_model=RankResult,
    summary="获取批次排序结果",
)
def batch_rank_result_endpoint(batch_id: str) -> RankResult:
    result = service.get_rank_result(batch_id)
    if result is None:
        progress = service.get_batch_progress(batch_id)
        if progress is None:
            raise HTTPException(status_code=404, detail=f"批次 {batch_id} 不存在")
        raise HTTPException(status_code=400, detail=f"批次尚未处理完成，当前状态: {progress.status}")
    return result
