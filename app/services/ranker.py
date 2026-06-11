from __future__ import annotations

from app.models.schemas import (
    CandidateRanking,
    MatchResult,
    ParsedResume,
    RankResult,
    RecommendationLevel,
    SuspicionReport,
)


def _score_to_recommendation(score: float, suspicion_count: int) -> RecommendationLevel:
    adjusted = score
    if suspicion_count >= 3:
        adjusted -= 15
    elif suspicion_count >= 2:
        adjusted -= 8
    elif suspicion_count >= 1:
        adjusted -= 3

    if adjusted >= 85:
        return RecommendationLevel.STRONGLY_RECOMMEND
    elif adjusted >= 70:
        return RecommendationLevel.RECOMMEND
    elif adjusted >= 50:
        return RecommendationLevel.CONSIDER
    else:
        return RecommendationLevel.NOT_RECOMMEND


def rank_candidates(
    resumes: list[ParsedResume],
    match_results: list[MatchResult],
    suspicion_reports: list[SuspicionReport],
    job_id: str,
    batch_id: str,
) -> RankResult:
    suspicion_map = {r.candidate_id: r for r in suspicion_reports}
    match_map = {r.candidate_id: r for r in match_results}
    name_map = {r.candidate_id: r.name for r in resumes}

    rankings: list[CandidateRanking] = []

    for match in match_results:
        cid = match.candidate_id
        suspicion = suspicion_map.get(cid)
        suspicion_count = len(suspicion.suspicions) if suspicion else 0

        recommendation = _score_to_recommendation(match.overall_score, suspicion_count)

        rankings.append(
            CandidateRanking(
                candidate_id=cid,
                name=name_map.get(cid, ""),
                overall_score=match.overall_score,
                recommendation=recommendation,
                match_result=match,
                suspicion_report=suspicion,
            )
        )

    rankings.sort(key=lambda r: r.overall_score, reverse=True)

    return RankResult(
        job_id=job_id,
        batch_id=batch_id,
        rankings=rankings,
    )
