from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.models.schemas import (
    BatchProgress,
    ComparisonSummary,
    HRFeedback,
)
from app.services.feedback_service import FeedbackStore

router = APIRouter(prefix="/api/v1/feedback", tags=["人工反馈"])

store = FeedbackStore.get_instance()


@router.post("", summary="提交HR反馈")
def submit_feedback_endpoint(feedback: HRFeedback) -> dict:
    batch = store.get_batch_progress(feedback.batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail=f"批次 {feedback.batch_id} 不存在")

    try:
        store.submit_feedback(feedback)
        return {"message": "反馈已提交", "batch_id": feedback.batch_id, "candidate_id": feedback.candidate_id}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"反馈提交失败: {str(e)}")


@router.get("/batch/{batch_id}", response_model=BatchProgress, summary="查询批次进度")
def get_batch_progress_endpoint(batch_id: str) -> BatchProgress:
    progress = store.get_batch_progress(batch_id)
    if progress is None:
        raise HTTPException(status_code=404, detail=f"批次 {batch_id} 不存在")
    return progress


@router.get(
    "/comparison/{batch_id}/{job_id}",
    response_model=ComparisonSummary,
    summary="候选人对比摘要",
)
def get_comparison_summary_endpoint(batch_id: str, job_id: str) -> ComparisonSummary:
    summary = store.generate_comparison_summary(batch_id, job_id)
    if summary is None:
        raise HTTPException(status_code=404, detail=f"批次 {batch_id} 或岗位 {job_id} 不存在")
    return summary
