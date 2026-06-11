from __future__ import annotations

import re
from datetime import date

from dateutil.relativedelta import relativedelta

from app.models.schemas import (
    EducationInfo,
    EducationLevel,
    ParsedResume,
    ProjectExperience,
    ResumeInput,
    WorkExperience,
)

_EDUCATION_LEVEL_ORDER: list[EducationLevel] = [
    EducationLevel.HIGH_SCHOOL,
    EducationLevel.COLLEGE,
    EducationLevel.BACHELOR,
    EducationLevel.MASTER,
    EducationLevel.DOCTOR,
]

_SKILL_KEYWORDS: dict[str, list[str]] = {
    "Python": ["python", "django", "flask", "fastapi", "pandas", "numpy", "scikit-learn"],
    "Java": ["java", "spring", "springboot", "spring-boot", "maven", "gradle"],
    "JavaScript": ["javascript", "js", "typescript", "ts", "react", "vue", "angular", "node"],
    "Go": ["go", "golang", "gin", "kratos"],
    "SQL": ["sql", "mysql", "postgresql", "oracle", "mongodb", "redis"],
    "Docker": ["docker", "kubernetes", "k8s", "容器化", "devops"],
    "AWS": ["aws", "ec2", "s3", "lambda", "云服务"],
    "Linux": ["linux", "shell", "bash", "centos", "ubuntu"],
    "Git": ["git", "github", "gitlab", "版本控制"],
    "CI/CD": ["ci/cd", "jenkins", "github actions", "流水线"],
    "机器学习": ["机器学习", "深度学习", "nlp", "tensorflow", "pytorch", "ai", "llm"],
    "项目管理": ["项目管理", "scrum", "敏捷", "jira", "pmp"],
}

_EDUCATION_PATTERNS: list[tuple[EducationLevel, re.Pattern]] = [
    (EducationLevel.DOCTOR, re.compile(r"(博士|Ph\.?D|Doctor)", re.IGNORECASE)),
    (EducationLevel.MASTER, re.compile(r"(硕士|Master|MBA|研究生)", re.IGNORECASE)),
    (EducationLevel.BACHELOR, re.compile(r"(本科|学士|Bachelor|大学本科)", re.IGNORECASE)),
    (EducationLevel.COLLEGE, re.compile(r"(大专|专科|College|高职)", re.IGNORECASE)),
    (EducationLevel.HIGH_SCHOOL, re.compile(r"(高中|High School)", re.IGNORECASE)),
]


def _calculate_work_years(experiences: list[WorkExperience]) -> float:
    total_months = 0
    for exp in experiences:
        end = exp.end_date or date.today()
        start = exp.start_date
        if start and end > start:
            delta = relativedelta(end, start)
            total_months += delta.years * 12 + delta.months
    return round(total_months / 12, 1)


def _extract_skills_from_text(text: str) -> list[str]:
    text_lower = text.lower()
    found: set[str] = set()
    for skill, keywords in _SKILL_KEYWORDS.items():
        for kw in keywords:
            if kw.lower() in text_lower:
                found.add(skill)
                break
    return sorted(found)


def _extract_education_from_text(text: str) -> list[EducationInfo]:
    results: list[EducationInfo] = []
    for level, pattern in _EDUCATION_PATTERNS:
        if pattern.search(text):
            school_match = re.search(r"([\u4e00-\u9fa5]{2,20}(?:大学|学院|学校))", text)
            school = school_match.group(1) if school_match else "未知学校"
            major_match = re.search(r"([\u4e00-\u9fa5]{2,15})(?:专业|方向)", text)
            major = major_match.group(1) if major_match else "未知专业"
            results.append(EducationInfo(school=school, major=major, level=level))
    return results


def _determine_highest_education(education: list[EducationInfo]) -> EducationLevel | None:
    if not education:
        return None
    highest_idx = -1
    for edu in education:
        try:
            idx = _EDUCATION_LEVEL_ORDER.index(edu.level)
            highest_idx = max(highest_idx, idx)
        except ValueError:
            pass
    return _EDUCATION_LEVEL_ORDER[highest_idx] if highest_idx >= 0 else None


def _extract_projects_from_text(text: str) -> list[ProjectExperience]:
    projects: list[ProjectExperience] = []
    project_pattern = re.compile(
        r"(?:项目[名称]?)[：:]\s*(.+?)(?:\n|$)", re.IGNORECASE
    )
    matches = project_pattern.findall(text)
    for i, name in enumerate(matches[:10], 1):
        techs: list[str] = []
        for skill, keywords in _SKILL_KEYWORDS.items():
            for kw in keywords:
                if kw.lower() in text.lower():
                    techs.append(skill)
                    break
        projects.append(
            ProjectExperience(
                name=name.strip(),
                role="项目成员",
                description="",
                technologies=list(dict.fromkeys(techs)),
            )
        )
    return projects


def parse_resume(resume: ResumeInput) -> ParsedResume:
    text = resume.raw_text

    skills = sorted(set(resume.skills + _extract_skills_from_text(text)))

    education = resume.education or _extract_education_from_text(text)

    work_experiences = resume.work_experiences

    project_experiences = resume.project_experiences or _extract_projects_from_text(text)

    total_work_years = _calculate_work_years(work_experiences)
    if total_work_years == 0 and work_experiences:
        years_match = re.search(r"(\d+(?:\.\d+)?)\s*年", text)
        if years_match:
            total_work_years = float(years_match.group(1))

    highest_education = _determine_highest_education(education)

    return ParsedResume(
        candidate_id=resume.candidate_id,
        name=resume.name,
        total_work_years=total_work_years,
        skills=skills,
        work_experiences=work_experiences,
        project_experiences=project_experiences,
        education=education,
        highest_education=highest_education,
    )
