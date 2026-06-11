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

    if len(experiences) < 2:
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
        re.compile(r"(?:独立|单独|一人|个人).{0,6}(?:负责|完成|开发|设计|主导|搭建).{0,10}(?:整个|全部|全套|完整|整套|全链路)", re.IGNORECASE),
        "声称独立完成整体项目/系统，表述可能夸大",
    ),
    (
        re.compile(r"(?:提升|提高|增加|增长|节省|减少|降低|优化).{0,8}(\d{2,4})%", re.IGNORECASE),
        "声称大幅量化提升，建议面试核实具体数据来源",
    ),
    (
        re.compile(r"(?:精通|专家|权威|顶级|大师|大牛|骨灰级)", re.IGNORECASE),
        "使用绝对化表述描述技能水平，需核实真实深度",
    ),
    (
        re.compile(r"(?:排名第一|Top\s*1|前1%|行业领先|业界领先|国内领先|国际领先)", re.IGNORECASE),
        "声称行业顶级排名，需核实背景和依据",
    ),
    (
        re.compile(r"(?:主导|负责|带领|带队).{0,6}(?:核心|整个|全部|整体).{0,8}(?:系统|架构|平台|项目)", re.IGNORECASE),
        "声称主导核心系统，建议确认具体权责范围",
    ),
]


def _collect_full_text(resume: ParsedResume) -> str:
    parts: list[str] = [resume.raw_text]
    for exp in resume.work_experiences:
        parts.append(exp.description)
        parts.append(exp.position)
    for proj in resume.project_experiences:
        parts.append(proj.description)
        parts.append(proj.role)
    return " ".join(parts)


def _check_exaggeration(resume: ParsedResume) -> list[SuspicionItem]:
    items: list[SuspicionItem] = []
    full_text = _collect_full_text(resume)

    seen_descriptions: set[str] = set()
    for pattern, description in _EXAGGERATION_PATTERNS:
        if description in seen_descriptions:
            continue
        match = pattern.search(full_text)
        if match:
            severity = "low"
            matched_text = match.group(0)
            if "%" in matched_text:
                try:
                    pct = float(match.group(1))
                    if pct >= 200:
                        severity = "medium"
                except (ValueError, IndexError):
                    pass
            items.append(
                SuspicionItem(
                    suspicion_type=SuspicionType.EXAGGERATION,
                    description=description,
                    severity=severity,
                    related_period=matched_text[:40],
                )
            )
            seen_descriptions.add(description)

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


def _check_contradictions(resume: ParsedResume) -> list[SuspicionItem]:
    items: list[SuspicionItem] = []

    if resume.work_experiences and resume.total_work_years > 0:
        from dateutil.relativedelta import relativedelta
        total_months = 0
        for exp in resume.work_experiences:
            end = exp.end_date or date.today()
            start = exp.start_date
            if start and end > start:
                delta = relativedelta(end, start)
                total_months += delta.years * 12 + delta.months
        calculated_years = round(total_months / 12, 1)
        diff = abs(resume.total_work_years - calculated_years)
        if diff > 1.5 and calculated_years > 0:
            items.append(
                SuspicionItem(
                    suspicion_type=SuspicionType.CONTRADICTION,
                    description=f"声称{resume.total_work_years}年经验，但工作经历合计仅{calculated_years}年，差距{diff:.1f}年",
                    severity="high" if diff > 3 else "medium",
                )
            )

    if resume.education and resume.work_experiences:
        grad_dates: list[date] = []
        for edu in resume.education:
            if edu.end_date:
                grad_dates.append(edu.end_date)
            elif edu.start_date:
                grad_dates.append(edu.start_date.replace(year=edu.start_date.year + 4))

        if grad_dates:
            earliest_grad = min(grad_dates)
            for exp in resume.work_experiences:
                if exp.start_date and exp.start_date < earliest_grad:
                    overlap_days = (earliest_grad - exp.start_date).days
                    if overlap_days > 365:
                        items.append(
                            SuspicionItem(
                                suspicion_type=SuspicionType.CONTRADICTION,
                                description=(
                                    f"工作经历({exp.company})开始于{exp.start_date}，"
                                    f"但毕业时间约{earliest_grad}，工作早于毕业{overlap_days // 365}年"
                                ),
                                severity="medium",
                                related_period=f"{exp.start_date} ~ {earliest_grad}",
                            )
                        )
                        break

    if resume.raw_text:
        years_match = re.search(r"(\d+(?:\.\d+)?)\s*年(?:工作)?经验", resume.raw_text)
        if years_match and resume.work_experiences:
            claimed = float(years_match.group(1))
            from dateutil.relativedelta import relativedelta
            total_months = 0
            for exp in resume.work_experiences:
                end = exp.end_date or date.today()
                start = exp.start_date
                if start and end > start:
                    delta = relativedelta(end, start)
                    total_months += delta.years * 12 + delta.months
            calculated = round(total_months / 12, 1)
            diff = abs(claimed - calculated)
            if diff > 1.5 and calculated > 0:
                already_detected = any("年经验" in s.description for s in items)
                if not already_detected:
                    items.append(
                        SuspicionItem(
                            suspicion_type=SuspicionType.CONTRADICTION,
                            description=f"正文声称{claimed}年经验，但工作经历合计约{calculated}年",
                            severity="medium",
                            related_period=years_match.group(0),
                        )
                    )

    if resume.raw_text and resume.education:
        skill_years_pattern = re.compile(r"([A-Za-z\u4e00-\u9fa5]+)\s*(\d+(?:\.\d+)?)\s*年(?:经验)")
        for match in skill_years_pattern.finditer(resume.raw_text):
            skill = match.group(1)
            years = float(match.group(2))
            if years >= 5 and len(skill) >= 2:
                grad_dates: list[date] = []
                for edu in resume.education:
                    if edu.end_date:
                        grad_dates.append(edu.end_date)
                    elif edu.start_date:
                        grad_dates.append(edu.start_date.replace(year=edu.start_date.year + 4))
                if grad_dates:
                    earliest_grad = min(grad_dates)
                    years_since_grad = (date.today() - earliest_grad).days / 365.25
                    if years > years_since_grad + 0.5:
                        items.append(
                            SuspicionItem(
                                suspicion_type=SuspicionType.CONTRADICTION,
                                description=(
                                    f"声称{skill}{years}年经验，但{earliest_grad.year}年才毕业，"
                                    f"毕业至今仅{years_since_grad:.1f}年"
                                ),
                                severity="high" if years - years_since_grad > 5 else "medium",
                                related_period=match.group(0),
                            )
                        )

    return items


def _generate_interview_focus_points(
    suspicions: list[SuspicionItem], resume: ParsedResume
) -> list[InterviewFocusPoint]:
    points: list[InterviewFocusPoint] = []
    topic_groups: dict[str, list[str]] = {}

    for suspicion in suspicions:
        if suspicion.suspicion_type == SuspicionType.FREQUENT_JOB_HOPPING:
            topic = "离职原因与职业稳定性"
            questions = [
                "请详细说明前几份工作的离职原因",
                "您对下一份工作的稳定性有什么预期？",
                "哪些因素会影响您在一家公司的长期留任？",
            ]
            if topic not in topic_groups:
                topic_groups[topic] = questions
            topic_groups.setdefault(f"__reason_{topic}", []).append(suspicion.description)
        elif suspicion.suspicion_type == SuspicionType.TIME_GAP:
            topic = "空档期活动"
            questions = [
                "请问这段时间您主要从事什么活动？",
                "空档期间是否有进修或自由职业经历？",
            ]
            if topic not in topic_groups:
                topic_groups[topic] = questions
            topic_groups.setdefault(f"__reason_{topic}", []).append(suspicion.description)
        elif suspicion.suspicion_type == SuspicionType.EXAGGERATION:
            topic = "经历细节核实"
            questions = [
                "能否详细描述相关项目的具体分工和您的实际贡献？",
                "提到的量化成果是否有可验证的数据来源？",
                "您在团队中具体承担什么角色？",
            ]
            if topic not in topic_groups:
                topic_groups[topic] = questions
            topic_groups.setdefault(f"__reason_{topic}", []).append(suspicion.description)
        elif suspicion.suspicion_type == SuspicionType.CONTRADICTION:
            topic = "信息一致性核实"
            questions = [
                "简历中部分信息似乎存在出入，请帮忙确认具体时间线",
                "您的工作起止时间和学历时间能否再详细说明？",
                "请核实实际工作年限与简历描述是否一致",
            ]
            if topic not in topic_groups:
                topic_groups[topic] = questions
            topic_groups.setdefault(f"__reason_{topic}", []).append(suspicion.description)

    for topic, questions in topic_groups.items():
        if topic.startswith("__reason_"):
            continue
        reasons = topic_groups.get(f"__reason_{topic}", [])
        reason_str = "；".join(reasons) if reasons else ""
        points.append(
            InterviewFocusPoint(
                topic=topic,
                reason=reason_str,
                suggested_questions=questions,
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
    suspicions.extend(_check_contradictions(resume))

    interview_focus_points = _generate_interview_focus_points(suspicions, resume)

    return SuspicionReport(
        candidate_id=resume.candidate_id,
        suspicions=suspicions,
        interview_focus_points=interview_focus_points,
    )
