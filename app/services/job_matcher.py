from __future__ import annotations

from app.models.schemas import (
    EducationLevel,
    JobRequirement,
    MatchResult,
    MissingCondition,
    ParsedResume,
    SkillMatch,
)

_EDUCATION_LEVEL_ORDER: list[EducationLevel] = [
    EducationLevel.HIGH_SCHOOL,
    EducationLevel.COLLEGE,
    EducationLevel.BACHELOR,
    EducationLevel.MASTER,
    EducationLevel.DOCTOR,
]


def _education_meets_requirement(
    actual: EducationLevel | None, required: EducationLevel | None
) -> bool:
    if required is None:
        return True
    if actual is None:
        return False
    try:
        actual_idx = _EDUCATION_LEVEL_ORDER.index(actual)
        required_idx = _EDUCATION_LEVEL_ORDER.index(required)
        return actual_idx >= required_idx
    except ValueError:
        return False


def _calculate_skill_score(
    resume_skills: list[str], job: JobRequirement
) -> tuple[float, list[SkillMatch], list[MissingCondition]]:
    resume_skills_lower = {s.lower() for s in resume_skills}
    matches: list[SkillMatch] = []
    missing: list[MissingCondition] = []

    required_matched = 0
    required_total = len(job.required_skills)

    for skill in job.required_skills:
        matched = skill.lower() in resume_skills_lower
        if matched:
            required_matched += 1
        else:
            missing.append(
                MissingCondition(category="必备技能", detail=f"缺少必备技能: {skill}")
            )
        matches.append(SkillMatch(skill=skill, matched=matched, is_required=True))

    preferred_matched = 0
    preferred_total = len(job.preferred_skills)

    for skill in job.preferred_skills:
        matched = skill.lower() in resume_skills_lower
        if matched:
            preferred_matched += 1
        else:
            missing.append(
                MissingCondition(category="加分技能", detail=f"缺少加分技能: {skill}")
            )
        matches.append(SkillMatch(skill=skill, matched=matched, is_required=False))

    if required_total == 0 and preferred_total == 0:
        skill_score = 80.0
    elif required_total == 0:
        skill_score = 80.0 + 20.0 * (preferred_matched / preferred_total) if preferred_total > 0 else 80.0
    else:
        required_ratio = required_matched / required_total
        preferred_bonus = (preferred_matched / preferred_total) * 20 if preferred_total > 0 else 0
        skill_score = min(100.0, required_ratio * 80.0 + preferred_bonus)

    return round(skill_score, 1), matches, missing


def _calculate_experience_score(
    work_years: float, min_years: float
) -> tuple[float, list[MissingCondition]]:
    missing: list[MissingCondition] = []
    if min_years <= 0:
        return 80.0, missing
    if work_years >= min_years:
        ratio = min(work_years / min_years, 2.0)
        score = min(100.0, 60.0 + 40.0 * (ratio - 1.0)) if ratio > 1.0 else 60.0 + 40.0 * (work_years / min_years)
    else:
        score = 60.0 * (work_years / min_years) if work_years > 0 else 0.0
        missing.append(
            MissingCondition(
                category="工作年限",
                detail=f"要求{min_years}年，实际{work_years}年，差距{round(min_years - work_years, 1)}年",
            )
        )
    return round(score, 1), missing


def _calculate_education_score(
    resume_edu: EducationLevel | None,
    required_edu: EducationLevel | None,
    required_major: str | None,
    resume_majors: list[str],
) -> tuple[float, list[MissingCondition]]:
    missing: list[MissingCondition] = []

    if required_edu is None and required_major is None:
        return 80.0, missing

    score = 100.0

    if required_edu is not None:
        if _education_meets_requirement(resume_edu, required_edu):
            try:
                actual_idx = _EDUCATION_LEVEL_ORDER.index(resume_edu)
                required_idx = _EDUCATION_LEVEL_ORDER.index(required_edu)
                if actual_idx > required_idx:
                    score = 100.0
                else:
                    score = 90.0
            except ValueError:
                score = 90.0
        else:
            score -= 40.0
            missing.append(
                MissingCondition(
                    category="学历",
                    detail=f"要求{required_edu.value}及以上，实际{resume_edu.value if resume_edu else '未知'}",
                )
            )

    if required_major is not None:
        major_matched = any(required_major in m for m in resume_majors)
        if not major_matched:
            score -= 15.0
            missing.append(
                MissingCondition(
                    category="专业",
                    detail=f"要求{required_major}相关专业，未匹配到对口专业",
                )
            )

    return round(max(0.0, score), 1), missing


def calculate_match(parsed_resume: ParsedResume, job: JobRequirement) -> MatchResult:
    skill_score, skill_matches, skill_missing = _calculate_skill_score(
        parsed_resume.skills, job
    )
    exp_score, exp_missing = _calculate_experience_score(
        parsed_resume.total_work_years, job.min_work_years
    )
    resume_majors = [edu.major for edu in parsed_resume.education if edu.major]
    edu_score, edu_missing = _calculate_education_score(
        parsed_resume.highest_education,
        job.min_education_level,
        job.required_major,
        resume_majors,
    )

    all_missing = skill_missing + exp_missing + edu_missing

    overall_score = round(
        skill_score * 0.45 + exp_score * 0.30 + edu_score * 0.25, 1
    )

    return MatchResult(
        candidate_id=parsed_resume.candidate_id,
        job_id=job.job_id,
        overall_score=overall_score,
        skill_score=skill_score,
        experience_score=exp_score,
        education_score=edu_score,
        skill_matches=skill_matches,
        missing_conditions=all_missing,
    )
