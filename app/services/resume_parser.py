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
    "Java": ["java", "spring", "springboot", "spring-boot", "spring boot", "maven", "gradle"],
    "JavaScript": ["javascript", "js", "typescript", "ts", "react", "vue", "angular", "node.js", "nodejs", "node"],
    "Go": ["golang", "go语言"],
    "SQL": ["sql", "mysql", "postgresql", "oracle", "mongodb", "redis", "数据库"],
    "Docker": ["docker", "kubernetes", "k8s", "容器化", "devops"],
    "AWS": ["aws", "ec2", "s3", "lambda", "云服务", "阿里云", "腾讯云"],
    "Linux": ["linux", "shell", "bash", "centos", "ubuntu"],
    "Git": ["git", "github", "gitlab", "版本控制"],
    "CI/CD": ["ci/cd", "jenkins", "github actions", "流水线"],
    "机器学习": ["机器学习", "深度学习", "nlp", "tensorflow", "pytorch", "ai", "llm", "大模型"],
    "项目管理": ["项目管理", "scrum", "敏捷", "jira", "pmp"],
}

_EDUCATION_PATTERNS: list[tuple[EducationLevel, re.Pattern]] = [
    (EducationLevel.DOCTOR, re.compile(r"(博士|Ph\.?D|Doctor(?:ate)?)", re.IGNORECASE)),
    (EducationLevel.MASTER, re.compile(r"(硕士|Master|MBA|研究生|学硕|专硕)", re.IGNORECASE)),
    (EducationLevel.BACHELOR, re.compile(r"(本科|学士|Bachelor|大学本科|本科学历)", re.IGNORECASE)),
    (EducationLevel.COLLEGE, re.compile(r"(大专|专科|College|高职|高专)", re.IGNORECASE)),
    (EducationLevel.HIGH_SCHOOL, re.compile(r"(高中|High School|中专)", re.IGNORECASE)),
]

_DATE_PATTERNS: list[re.Pattern] = [
    re.compile(r"(\d{4})[年.\-](\d{1,2})[月.\-]?(\d{0,2})"),
    re.compile(r"(\d{4})"),
]

_COMPANY_KEYWORDS = [
    "公司", "科技", "互联网", "软件", "信息", "网络", "集团", "有限",
    "股份", "技术", "数据", "智能", "通信", "电子", "数字", "控股",
]

_POSITION_KEYWORDS = [
    "工程师", "开发", "经理", "主管", "总监", "负责人", "架构师", "分析师",
    "设计师", "产品", "运营", "测试", "运维", "专员", "助理", "顾问",
    "高级", "资深", "首席", "初级", "中级", "实习",
]

_SECTION_HEADERS = [
    "工作经历", "工作经验", "职业经历", "工作背景", "职业背景",
    "项目经历", "项目经验", "项目背景",
    "教育经历", "教育背景", "教育经验", "学历",
    "个人简介", "自我评价", "技能", "专业技能",
]


def _parse_date_from_text(text: str) -> date | None:
    for pattern in _DATE_PATTERNS:
        match = pattern.search(text)
        if match:
            groups = match.groups()
            year = int(groups[0])
            month = int(groups[1]) if len(groups) > 1 and groups[1] else 1
            day = int(groups[2]) if len(groups) > 2 and groups[2] else 1
            if month < 1 or month > 12:
                month = 1
            if day < 1 or day > 31:
                day = 1
            try:
                return date(year, month, day)
            except ValueError:
                continue
    return None


def _parse_date_range(text: str) -> tuple[date | None, date | None]:
    parts = re.split(r"[-—~至到]", text)
    if len(parts) >= 2:
        start = _parse_date_from_text(parts[0])
        end_str = parts[1].strip()
        if "至今" in end_str or "现在" in end_str or "当前" in end_str:
            end = None
        else:
            end = _parse_date_from_text(end_str)
        return start, end
    return None, None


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


def _split_sections(text: str) -> dict[str, str]:
    sections: dict[str, str] = {}
    current_section = "简介"
    current_content: list[str] = []

    lines = text.split("\n")
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        is_header = False
        for header in _SECTION_HEADERS:
            if re.match(r"^[【\[]?" + re.escape(header) + r"[】\]]?\s*[:：]?$", stripped) or stripped == header:
                if current_content:
                    sections[current_section] = "\n".join(current_content)
                current_section = header
                current_content = []
                is_header = True
                break
        if not is_header:
            current_content.append(stripped)
    if current_content:
        sections[current_section] = "\n".join(current_content)
    return sections


def _extract_work_experiences_from_text(text: str) -> list[WorkExperience]:
    experiences: list[WorkExperience] = []

    section = ""
    sections = _split_sections(text)
    for key in ["工作经历", "工作经验", "职业经历", "工作背景", "职业背景"]:
        if key in sections:
            section = sections[key]
            break

    if not section:
        pattern = re.compile(
            r"(\d{4}[年.\-]\d{0,2}[月.\-]?\d{0,2}\s*[-—~至到]\s*(?:\d{4}[年.\-]\d{0,2}[月.\-]?\d{0,2}|至今|现在|当前))"
            r"[，,\s]+(.+?)(?:公司|科技|互联网|软件|信息|网络|集团|有限|股份|技术|数据|智能|通信)",
            re.IGNORECASE,
        )
        matches = pattern.findall(text)
        if not matches:
            return experiences

    lines = section.split("\n") if section else []
    if not lines:
        lines = text.split("\n")

    current_exp: dict | None = None
    buffer: list[str] = []

    for line in lines:
        stripped = line.strip()
        if not stripped:
            if current_exp and buffer:
                current_exp["description"] = " ".join(buffer)
            continue

        date_match = re.search(
            r"(\d{4})[年.\-](\d{1,2})?[月.\-]?(\d{0,2})\s*[-—~至到]\s*((?:\d{4})[年.\-]?(?:\d{0,2})?[月.\-]?\d{0,2}|至今|现在|当前)",
            stripped,
        )

        if date_match:
            if current_exp and buffer:
                current_exp["description"] = " ".join(buffer)
                experiences.append(_build_work_exp(current_exp))

            start_str = date_match.group(0).split("-")[0].split("—")[0].split("~")[0].split("至")[0].split("到")[0].strip()
            end_str = date_match.group(0)[date_match.start(4):] if date_match.group(4) else ""

            start = _parse_date_from_text(start_str)
            end = None if "至今" in end_str or "现在" in end_str else _parse_date_from_text(end_str)

            remaining = stripped[:date_match.start()] + stripped[date_match.end():]
            remaining = remaining.strip(" ,，-—")

            company = "未知公司"
            position = ""
            for kw in _COMPANY_KEYWORDS:
                m = re.search(r"([\u4e00-\u9fa5A-Za-z0-9（）()]+?" + kw + r"[\u4e00-\u9fa5A-Za-z0-9（）()]*)", remaining)
                if m:
                    company = m.group(1)
                    remaining = remaining.replace(m.group(1), "").strip(" ,，-—/")
                    break

            for kw in _POSITION_KEYWORDS:
                if kw in remaining:
                    pos_idx = remaining.find(kw)
                    position = remaining[max(0, pos_idx - 8):].strip(" ,，-—/")
                    break
            if not position and remaining:
                position = remaining.strip(" ,，-—/")

            current_exp = {
                "company": company,
                "position": position or "工程师",
                "start_date": start,
                "end_date": end,
            }
            buffer = []
        elif current_exp:
            buffer.append(stripped)

    if current_exp:
        if buffer:
            current_exp["description"] = " ".join(buffer)
        experiences.append(_build_work_exp(current_exp))

    if not experiences:
        fallback_pattern = re.compile(
            r"(\d{4})[年.\-]\s*(\d{4})[年.\-]?\s*[在就职于]\s*([\u4e00-\u9fa5A-Za-z0-9（）()]+?(?:公司|科技|互联网|软件|集团))",
        )
        for m in fallback_pattern.finditer(text):
            start = _parse_date_from_text(m.group(1))
            end = _parse_date_from_text(m.group(2))
            experiences.append(
                WorkExperience(
                    company=m.group(3),
                    position="",
                    start_date=start or date(2000, 1, 1),
                    end_date=end,
                    description="",
                )
            )

    return experiences


def _build_work_exp(data: dict) -> WorkExperience:
    return WorkExperience(
        company=data.get("company", "未知公司"),
        position=data.get("position", ""),
        start_date=data.get("start_date") or date(2000, 1, 1),
        end_date=data.get("end_date"),
        description=data.get("description", ""),
    )


def _extract_projects_from_text(text: str) -> list[ProjectExperience]:
    projects: list[ProjectExperience] = []

    sections = _split_sections(text)
    section = ""
    for key in ["项目经历", "项目经验", "项目背景"]:
        if key in sections:
            section = sections[key]
            break

    global_skills = _extract_skills_from_text(text)

    if not section:
        pattern = re.compile(r"(?:项目[名称名]?)[：:]\s*(.+?)(?:\n|$)", re.IGNORECASE)
        matches = pattern.findall(text)
        for name in matches[:8]:
            name = name.strip()
            if not name:
                continue
            projects.append(
                ProjectExperience(
                    name=name,
                    role="项目成员",
                    description="",
                    technologies=global_skills[:],
                )
            )
        return projects

    lines = section.split("\n")
    current_proj: dict | None = None
    buffer: list[str] = []

    def _finalize_project(proj: dict, buf: list[str]) -> ProjectExperience:
        desc = " ".join(buf) if buf else ""
        proj["description"] = desc
        techs_from_desc = _extract_skills_from_text(desc)
        if not techs_from_desc:
            techs = global_skills[:]
        else:
            techs = techs_from_desc
        proj["technologies"] = techs
        return _build_project_exp(proj)

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue

        if re.match(r"^[【\[\d.\-]+", stripped) or "项目" in stripped[:10]:
            if current_proj:
                projects.append(_finalize_project(current_proj, buffer))

            name = stripped.strip("【】[] 0123456789.-")
            name = re.sub(r"^项目[名称]?[:：]?\s*", "", name)
            current_proj = {
                "name": name[:50] if name else "未命名项目",
                "role": "项目成员",
            }
            buffer = []

            role_match = re.search(r"(?:担任|负责|角色)[：:，, ]\s*(.+?)(?:\n|$)", stripped)
            if role_match:
                role_text = role_match.group(1).strip(" ，,。.")
                role_text = re.split(r"[,，。.；;]", role_text)[0].strip()
                if role_text:
                    current_proj["role"] = role_text
        elif current_proj:
            buffer.append(stripped)

            if current_proj["role"] == "项目成员":
                role_match = re.search(r"(?:担任|负责|角色)[：:，, ]\s*(.+)", stripped)
                if role_match:
                    role_text = role_match.group(1).strip(" ，,。.")
                    role_text = re.split(r"[,，。.；;]", role_text)[0].strip()
                    if role_text:
                        current_proj["role"] = role_text

    if current_proj:
        projects.append(_finalize_project(current_proj, buffer))

    return projects


def _build_project_exp(data: dict) -> ProjectExperience:
    return ProjectExperience(
        name=data.get("name", "未命名项目"),
        role=data.get("role", "项目成员"),
        description=data.get("description", ""),
        technologies=data.get("technologies", []),
    )


def _extract_education_from_text(text: str) -> list[EducationInfo]:
    results: list[EducationInfo] = []
    seen_levels: set[EducationLevel] = set()

    sections = _split_sections(text)
    section = ""
    for key in ["教育经历", "教育背景", "教育经验", "学历"]:
        if key in sections:
            section = sections[key]
            break

    target_text = section if section else text

    for level, pattern in _EDUCATION_PATTERNS:
        if level in seen_levels:
            continue
        match = pattern.search(target_text)
        if match:
            school = "未知学校"
            major = "未知专业"

            school_patterns = [
                r"([\u4e00-\u9fa5]{2,20}(?:大学|学院|学校|研究院|研究所))",
                r"([A-Za-z\s]+University)",
                r"([A-Za-z\s]+College)",
            ]
            for sp in school_patterns:
                sm = re.search(sp, target_text, re.IGNORECASE)
                if sm:
                    school = sm.group(1).strip()
                    break

            major_patterns = [
                r"([\u4e00-\u9fa5A-Za-z]{2,15})(?:专业|方向)",
                r"专业[：:]\s*([\u4e00-\u9fa5A-Za-z\s]{2,20})",
            ]
            for mp in major_patterns:
                mm = re.search(mp, target_text)
                if mm:
                    major = mm.group(1).strip()
                    break

            if major == "未知专业" and section:
                school_pattern = r"[\u4e00-\u9fa5]{2,20}(?:大学|学院|学校)"
                degree_pattern = r"(博士|硕士|本科|大专|专科|高中)"
                sm = re.search(school_pattern, target_text)
                dm = re.search(degree_pattern, target_text)
                if sm and dm:
                    start = sm.end()
                    end = dm.start()
                    if start < end:
                        middle = target_text[start:end].strip(" ，,、\t")
                        if middle and len(middle) <= 20:
                            major = middle

            start_date = _parse_date_from_text(target_text)

            results.append(
                EducationInfo(
                    school=school,
                    major=major,
                    level=level,
                    start_date=start_date,
                )
            )
            seen_levels.add(level)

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


def parse_resume(resume: ResumeInput) -> ParsedResume:
    text = resume.raw_text

    parsed_work = _extract_work_experiences_from_text(text)
    if not resume.work_experiences:
        work_experiences = parsed_work
    else:
        work_experiences = resume.work_experiences

    parsed_projects = _extract_projects_from_text(text)
    if not resume.project_experiences:
        project_experiences = parsed_projects
    else:
        project_experiences = resume.project_experiences

    parsed_education = _extract_education_from_text(text)
    if not resume.education:
        education = parsed_education
    else:
        education = resume.education

    text_skills = _extract_skills_from_text(text)
    skills = sorted(set(resume.skills + text_skills))

    total_work_years = _calculate_work_years(work_experiences)
    if total_work_years == 0:
        years_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:年(?:工作)?经验|工作经验)", text)
        if years_match:
            total_work_years = float(years_match.group(1))

    highest_education = _determine_highest_education(education)

    return ParsedResume(
        candidate_id=resume.candidate_id,
        name=resume.name,
        raw_text=text,
        total_work_years=total_work_years,
        skills=skills,
        work_experiences=work_experiences,
        project_experiences=project_experiences,
        education=education,
        highest_education=highest_education,
    )
