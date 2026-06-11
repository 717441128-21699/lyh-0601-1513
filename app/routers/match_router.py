from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.models.schemas import JobRequirement, MatchResult, ParsedResume
from app.services.job_matcher import calculate_match

router = APIRouter(prefix="/api/v1/match", tags=["岗位匹配"])


class MatchRequest(dict):
    pass


from pydantic import BaseModel, Field


class MatchRequestBody(BaseModel):
    resume: ParsedResume
    job: JobRequirement


@router.post("", response_model=MatchResult, summary="岗位匹配度计算")
def match_endpoint(body: MatchRequestBody) -> MatchResult:
    try:
        result = calculate_match(body.resume, body.job)
        return result
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"匹配计算失败: {str(e)}")
