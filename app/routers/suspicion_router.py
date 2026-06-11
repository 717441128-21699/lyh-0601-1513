from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.models.schemas import ParsedResume, ResumeInput, SuspicionReport
from app.services.resume_parser import parse_resume
from app.services.suspicion_detector import detect_suspicions

router = APIRouter(prefix="/api/v1/suspicion", tags=["疑点提示"])


class SuspicionRequest(BaseModel):
    resume: ParsedResume | None = None
    candidate_id: str | None = None
    name: str | None = None
    raw_text: str | None = None


@router.post("", response_model=SuspicionReport, summary="疑点检测")
def suspicion_endpoint(body: SuspicionRequest) -> SuspicionReport:
    try:
        parsed: ParsedResume
        if body.resume is not None:
            parsed = body.resume
        elif body.raw_text:
            resume_input = ResumeInput(
                candidate_id=body.candidate_id or "unknown",
                name=body.name or "未知",
                raw_text=body.raw_text,
            )
            parsed = parse_resume(resume_input)
        else:
            raise ValueError("请提供 resume 或 raw_text 参数")
        result = detect_suspicions(parsed)
        return result
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"疑点检测失败: {str(e)}")
