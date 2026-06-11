from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.models.schemas import ParsedResume, SuspicionReport
from app.services.suspicion_detector import detect_suspicions

router = APIRouter(prefix="/api/v1/suspicion", tags=["疑点提示"])


class SuspicionRequest(BaseModel):
    resume: ParsedResume


@router.post("", response_model=SuspicionReport, summary="疑点检测")
def suspicion_endpoint(body: SuspicionRequest) -> SuspicionReport:
    try:
        result = detect_suspicions(body.resume)
        return result
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"疑点检测失败: {str(e)}")
