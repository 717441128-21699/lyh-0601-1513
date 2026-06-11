from __future__ import annotations

import re
from datetime import date, timedelta

from app.models.schemas import (
    InterviewFocusPoint,
    ParsedResume,
    SuspicionItem,
    SuspicionReport,
    SuspicionType,
)


def _check_frequent_job_hopping(
    resume: ParsedResume,
) -> list[SuspicionItem]:
    items: list[SuspicionItem] = []
    experiences = sorted(resume.work_experiences, key=lambda e: e.start_date)

    if len(experiences) < 3:
        return items

    short_stints: list[str] = []
    for exp in experiences:
        end = exp.end_date or date.today()
        duration_days = (end - exp.start_date).days
        if duration_days < 180:
            short_stints.append(f"{exp.company}({duration_days // 30}个月)")

    if len(short_stints) >= 3:
        items.append(
            SuspicionItem(
                suspicion_type=SuspicionType.FREQUENT_JOB_HOPPING,
                description=f"存在{len(short_stints)}段短期工作经历: {', '.join(short_stints)}",
                severity="high",
            )
        )
    elif len(short_stints) >= 2:
        items.append(
            SuspicionItem(
                suspicion_type=SuspicionType.FREQUENT_JOB_HOPPING,
                description=f"存在{len(short_stints)}段短期工作经历: {', '.join(short_stints)}",
                severity="medium",
            )
        )

    consecutive_short = 0
    for exp in experiences:
        end = exp.end_date or date.today()
        duration_days = (end - exp.start_date).days
        if duration_days < 365:
            consecutive_short += 1
        else:
            consecutive_short = 0
        if consecutive_short >= 3:
            items.append(
                SuspicionItem(
                    suspicion_type=SuspicionType.FREQUENT_JOB_HOPPING,
                    description="连续3段及以上工作经历不足1年，稳定性存疑",
                    severity="high",
                )
            )
            break

    return items


def _check_time_gaps(resume: ParsedResume) -> list[SuspicionItem]:
    items: list[SuspicionItem] = []
    experiences = sorted(resume.work_experiences, key=lambda e: e.start_date)

    if len(experiences) < 2:
        return items

    for i in range(1, len(experiences)):
        prev_end = experiences[i - 1].end_date
        curr_start = experiences[i].start_date
        if prev_end and curr_start:
            gap_days = (curr_start - prev_end).days
            if gap_days > 90:
                severity = "high" if gap_days > 180 else "medium"
                items.append(
                    SuspicionItem(
                        suspicion_type=SuspicionType.TIME_GAP,
                        description=(
                            f"{experiences[i-1].company}与{experiences[i].company}之间"
                            f"存在{gap_days}天空档期"
                        ),
                        severity=severity,
                        related_period=f"{prev_end} ~ {curr_start}",
                    )
                )

    return items


_EXAGGERATION_PATTERNS: list[tuple[re.Pattern, str]] = [
    (
        re.compile(r"(?:独立|单独|一人|个人).{0,6}(?:负责|完成|开发|设计|主导).{0,10}(?:整个|全部|全套|完整)", re.IGNORECASE),
        "声称独立完成整体项目，表述可能夸大",
    ),
    (
        re.compile(r"(?:提升|提高|增加|节省|减少|降低).{0,6}(\d{2,4})%", re.IGNORECASE),
        "声称大幅量化提升，建议面试核实",
    ),
    (
        re.compile(r"(?:精通|专家|权威|资深|大师|大牛)", re.IGNORECASE),
        "使用绝对化表述描述技能水平",
    ),
    (
        re.compile(r"(?:排名第一|Top\s*1|前1%|行业领先|业界领先)", re.IGNORECASE),
        "声称行业顶级排名，需核实",
    ),
]


def _check_exaggeration(resume: ParsedResume) -> list[SuspicionItem]:
    items: list[SuspicionItem] = []
    texts_to_check: list[str] = [resume.name]
    for exp in resume.work_experiences:
        texts_to_check.append(exp.description)
    for proj in resume.project_experiences:
        texts_to_check.append(proj.description)
    combined_text = " ".join(texts_to_check)

    for pattern, description in _EXAGGERATION_PATTERNS:
        match = pattern.search(combined_text)
        if match:
            items.append(
                SuspicionItem(
                    suspicion_type=SuspicionType.EXAGGERATION,
                    description=description,
                    severity="low",
                )
            )

    if resume.total_work_years > 0 and resume.total_work_years < 3:
        senior_keywords = ["架构师", "技术总监", "CTO", "首席", "负责人", "主管"]
        for exp in resume.work_experiences:
            if any(kw in exp.position for kw in senior_keywords):
                items.append(
                    SuspicionItem(
                        suspicion_type=SuspicionType.EXAGGERATION,
                        description=f"工作年限仅{resume.total_work_years}年但担任'{exp.position}'，职级可能夸大",
                        severity="medium",
                    )
                )
                break

    return items


def _generate_interview_focus_points(
    suspicions: list[SuspicionItem], resume: ParsedResume
) -> list[InterviewFocusPoint]:
    points: list[InterviewFocusPoint] = []

    for suspicion in suspicions:
        if suspicion.suspicion_type == SuspicionType.FREQUENT_JOB_HOPPING:
            points.append(
                InterviewFocusPoint(
                    topic="离职原因与职业稳定性",
                    reason=suspicion.description,
                    suggested_questions=[
                        "请详细说明前几份工作的离职原因",
                        "您对下一份工作的稳定性有什么预期？",
                        "哪些因素会影响您在一家公司的长期留任？",
                    ],
                )
            )
        elif suspicion.suspicion_type == SuspicionType.TIME_GAP:
            points.append(
                InterviewFocusPoint(
                    topic="空档期活动",
                    reason=suspicion.description,
                    suggested_questions=[
                        "请问这段时间您主要从事什么活动？",
                        "空档期间是否有进修或自由职业经历？",
                    ],
                )
            )
        elif suspicion.suspicion_type == SuspicionType.EXAGGERATION:
            points.append(
                InterviewFocusPoint(
                    topic="经历细节核实",
                    reason=suspicion.description,
                    suggested_questions=[
                        "能否详细描述这个项目的具体分工和您的实际贡献？",
                        "提到的量化成果是否有可验证的数据来源？",
                    ],
                )
            )

    if not resume.skills:
        points.append(
            InterviewFocusPoint(
                topic="技术能力评估",
                reason="简历中未识别到明确技能关键词",
                suggested_questions=[
                    "请介绍您最擅长的技术栈",
                    "能否描述近期项目中使用的技术方案？",
                ],
            )
        )

    return points


def detect_suspicions(resume: ParsedResume) -> SuspicionReport:
    suspicions: list[SuspicionItem] = []
    suspicions.extend(_check_frequent_job_hopping(resume))
    suspicions.extend(_check_time_gaps(resume))
    suspicions.extend(_check_exaggeration(resume))

    interview_focus_points = _generate_interview_focus_points(suspicions, resume)

    return SuspicionReport(
        candidate_id=resume.candidate_id,
        suspicions=suspicions,
        interview_focus_points=interview_focus_points,
    )
