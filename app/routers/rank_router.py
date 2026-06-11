from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.models.schemas import (
    BatchProgress,
    BatchProgressDetail,
    BatchReviewSummary,
    CandidateProfile,
    CandidateSearchRequest,
    CandidateSearchResult,
    CrossJobComparisonRequest,
    CrossJobComparisonResult,
    JobRequirement,
    ParsedResume,
    RankResult,
    RecommendationLevel,
    ResumeInput,
    ReviewStatus,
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

        for ranking in rank_result.rankings:
            parsed = next((p for p in parsed_resumes if p.candidate_id == ranking.candidate_id), None)
            if parsed:
                service._update_profile(ranking.candidate_id, ranking.name, parsed, batch_id, body.job, ranking)
            status_key = f"{batch_id}_{ranking.candidate_id}_{body.job.job_id}"
            service._candidate_review_status[status_key] = ReviewStatus.PENDING_REVIEW
        service._save()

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


@router.post(
    "/api/v1/batch/cross-job",
    response_model=AsyncRankResponse,
    summary="多岗位横向对比批次",
)
def cross_job_endpoint(body: CrossJobComparisonRequest) -> AsyncRankResponse:
    if not body.resumes:
        raise HTTPException(status_code=400, detail="候选人列表不能为空")
    if not body.jobs:
        raise HTTPException(status_code=400, detail="岗位列表不能为空")

    try:
        batch_id = service.create_multi_job_batch(body.resumes, body.jobs)
        service.process_multi_job_batch_async(batch_id)
        return AsyncRankResponse(
            batch_id=batch_id,
            status="pending",
            message=f"多岗位对比批次已提交，共{len(body.resumes)}人×{len(body.jobs)}岗位",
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


@router.get(
    "/api/v1/batch/{batch_id}/cross-job",
    response_model=CrossJobComparisonResult,
    summary="获取多岗位对比结果",
)
def batch_cross_job_result_endpoint(batch_id: str) -> CrossJobComparisonResult:
    result = service.get_cross_job_result(batch_id)
    if result is None:
        progress = service.get_batch_progress(batch_id)
        if progress is None:
            raise HTTPException(status_code=404, detail=f"批次 {batch_id} 不存在")
        raise HTTPException(status_code=400, detail=f"批次尚未处理完成或不是多岗位批次，当前状态: {progress.status}")
    return result


@router.get(
    "/api/v1/batch/{batch_id}/{job_id}/review",
    response_model=BatchReviewSummary,
    summary="批次复核汇总（按状态分组+操作记录）",
)
def batch_review_summary_endpoint(batch_id: str, job_id: str) -> BatchReviewSummary:
    summary = service.get_review_summary(batch_id, job_id)
    if summary is None:
        raise HTTPException(status_code=404, detail=f"批次 {batch_id} 或岗位 {job_id} 不存在")
    return summary


@router.post(
    "/api/v1/candidates/search",
    response_model=CandidateSearchResult,
    summary="候选人库搜索筛选",
)
def search_candidates_endpoint(request: CandidateSearchRequest) -> CandidateSearchResult:
    return service.search_candidates(request)


@router.get(
    "/api/v1/candidate/{candidate_id}/profile",
    response_model=CandidateProfile,
    summary="查询候选人画像",
)
def candidate_profile_endpoint(candidate_id: str) -> CandidateProfile:
    profile = service.get_candidate_profile(candidate_id)
    if profile is None:
        raise HTTPException(status_code=404, detail=f"候选人 {candidate_id} 暂无画像数据")
    return profile
