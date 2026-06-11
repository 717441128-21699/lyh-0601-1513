from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.models.schemas import (
    BatchFeedbackRecords,
    BatchProgress,
    ComparisonSummary,
    HRFeedback,
)
from app.services.feedback_service import BatchService

router = APIRouter(prefix="/api/v1/feedback", tags=["人工反馈"])

service = BatchService.get_instance()


@router.post("", summary="提交HR反馈")
def submit_feedback_endpoint(feedback: HRFeedback) -> dict:
    batch = service.get_batch_progress(feedback.batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail=f"批次 {feedback.batch_id} 不存在")

    try:
        service.submit_feedback(feedback)
        return {
            "message": "反馈已提交",
            "batch_id": feedback.batch_id,
            "candidate_id": feedback.candidate_id,
            "adjusted_recommendation": feedback.adjusted_recommendation,
            "adjusted_score": feedback.adjusted_score,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"反馈提交失败: {str(e)}")


@router.get("/batch/{batch_id}", response_model=BatchProgress, summary="查询批次进度")
def get_batch_progress_endpoint(batch_id: str) -> BatchProgress:
    progress = service.get_batch_progress(batch_id)
    if progress is None:
        raise HTTPException(status_code=404, detail=f"批次 {batch_id} 不存在")
    return progress


@router.get(
    "/batch/{batch_id}/{job_id}/records",
    response_model=BatchFeedbackRecords,
    summary="按批次查询反馈记录",
)
def get_batch_feedback_records_endpoint(batch_id: str, job_id: str) -> BatchFeedbackRecords:
    progress = service.get_batch_progress(batch_id)
    if progress is None:
        raise HTTPException(status_code=404, detail=f"批次 {batch_id} 不存在")

    records = service.get_batch_feedbacks(batch_id, job_id)
    return records


@router.get(
    "/comparison/{batch_id}/{job_id}",
    response_model=ComparisonSummary,
    summary="候选人对比摘要",
)
def get_comparison_summary_endpoint(batch_id: str, job_id: str) -> ComparisonSummary:
    summary = service.generate_comparison_summary(batch_id, job_id)
    if summary is None:
        raise HTTPException(
            status_code=404,
            detail=f"批次 {batch_id} 或岗位 {job_id} 不存在，或批次尚未处理完成",
        )
    return summary
