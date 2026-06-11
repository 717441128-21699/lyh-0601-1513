from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.models.schemas import JobRequirement, ParsedResume, ResumeInput
from app.services.resume_parser import parse_resume

router = APIRouter(prefix="/api/v1/parse", tags=["简历解析"])


@router.post("", response_model=ParsedResume, summary="解析简历")
def parse_resume_endpoint(resume: ResumeInput) -> ParsedResume:
    try:
        result = parse_resume(resume)
        return result
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"简历解析失败: {str(e)}")
