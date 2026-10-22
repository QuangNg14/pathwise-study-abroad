"""Study-abroad journey: profile rules (minor gate, consent), the per-goal stage checklist,
the per-pillar waitlist and the private calendar-feed token."""

import hashlib
import hmac
import re
import secrets
import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.consent import ConsentPurpose
from app.models.journey import JourneyProfile, JourneyWaitlist
from app.models.user import User
from app.schemas.journey import JourneyProfileIn, WaitlistIn
from app.services import catalog, consents, guardian

MINOR_BLOCKED = "minor_blocked"
CONSENT_REQUIRED = "journey_profile_consent_required"
PROFILE_MISSING = "journey_profile_missing"
ADULT_AGE = 18
# Bump when the waitlist privacy note changes; stored on every signup as evidence.
WAITLIST_CONSENT_VERSION = "2026-10-17"
PLAN_VERSION = "2026-10-17"
DEADLINE_WINDOW_DAYS = 365
PLAN_DEADLINE_LIMIT = 8
_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{32,64}$")
_GOAL_LEVEL = {"undergrad": "bachelor", "master": "master", "phd": "phd"}


# ── Plan content (sourced from the study-abroad playbooks; bump PLAN_VERSION on edits) ──


@dataclass(frozen=True)
class Step:
    key: str
    en: str
    vi: str
    href: str | None = None


@dataclass(frozen=True)
class Stage:
    key: str
    en: str
    vi: str
    steps: tuple[Step, ...]


PLANS: dict[str, tuple[Stage, ...]] = {
    "job": (
        Stage(
            "job.prepare",
            "Get interview ready",
            "Sẵn sàng phỏng vấn",
            (
                Step(
                    "job.resume",
                    "Build or update your resume",
                    "Tạo hoặc cập nhật CV",
                    "/dashboard",
                ),
                Step(
                    "job.questions",
                    "Study real interview questions for your target companies",
                    "Ôn câu hỏi phỏng vấn thật của công ty bạn nhắm tới",
                    "/questions",
                ),
                Step(
                    "job.mock",
                    "Run a mock interview",
                    "Luyện một buổi phỏng vấn thử",
                    "/practice",
                ),
            ),
        ),
        Stage(
            "job.search",
            "Apply and follow up",
            "Nộp đơn và theo dõi",
            (
                Step(
                    "job.track",
                    "Track every application in one place",
                    "Theo dõi mọi đơn ứng tuyển ở một nơi",
                    "/applications",
                ),
                Step(
                    "job.network",
                    "Ask for referrals with a short, specific message",
                    "Xin giới thiệu (referral) bằng tin nhắn ngắn và cụ thể",
                    "/networking",
                ),
            ),
        ),
    ),
    "undergrad": (
        Stage(
            "undergrad.explore",
            "Set the direction",
            "Định hướng",
            (
                Step(
                    "undergrad.budget",
                    "Agree a yearly budget band with your family before building a list",
                    "Thống nhất ngân sách mỗi năm với gia đình trước khi lập danh sách trường",
                ),
                Step(
                    "undergrad.destinations",
                    "Compare destinations: US, UK, Canada, Australia, Singapore, Korea, Japan",
                    "So sánh điểm đến: Mỹ, Anh, Canada, Úc, Singapore, Hàn Quốc, Nhật Bản",
                ),
                Step(
                    "undergrad.spike",
                    "Pick 1 or 2 activity themes with depth and measurable impact",
                    "Chọn 1 đến 2 chủ đề hoạt động có chiều sâu và kết quả đo được",
                ),
            ),
        ),
        Stage(
            "undergrad.tests",
            "Tests and records",
            "Chứng chỉ và học bạ",
            (
                Step(
                    "undergrad.english",
                    "Book an English test (IELTS, TOEFL iBT or Duolingo English Test)",
                    "Đăng ký thi tiếng Anh (IELTS, TOEFL iBT hoặc Duolingo English Test)",
                ),
                Step(
                    "undergrad.sat",
                    "Check each school's SAT or ACT policy for this cycle",
                    "Kiểm tra chính sách SAT hoặc ACT của từng trường cho mùa tuyển này",
                ),
                Step(
                    "undergrad.transcripts",
                    "Arrange certified English transcripts and a school profile",
                    "Chuẩn bị bảng điểm dịch thuật công chứng và hồ sơ giới thiệu trường",
                ),
            ),
        ),
        Stage(
            "undergrad.list",
            "School list",
            "Danh sách trường",
            (
                Step(
                    "undergrad.school_list",
                    "List 10 to 15 schools: 2-4 reach, 5-7 target, 3-4 likely and affordable",
                    "Lập danh sách 10 đến 15 trường: 2-4 trường khó, 5-7 vừa sức, "
                    "3-4 trường chắc đỗ và đủ khả năng chi trả",
                ),
                Step(
                    "undergrad.aid_policy",
                    "Label each school's aid policy for international students",
                    "Ghi rõ chính sách hỗ trợ tài chính cho sinh viên quốc tế của từng trường",
                    "/scholarships",
                ),
            ),
        ),
        Stage(
            "undergrad.apply",
            "Applications",
            "Hồ sơ",
            (
                Step(
                    "undergrad.activities",
                    "Write the activity list: 10 slots, 150 characters each",
                    "Viết danh sách hoạt động: 10 mục, mỗi mục 150 ký tự",
                ),
                Step(
                    "undergrad.essay",
                    "Brainstorm, outline and write your own main essay (650 words)",
                    "Lên ý tưởng, dàn ý và tự viết bài luận chính (650 từ)",
                ),
                Step(
                    "undergrad.recommenders",
                    "Brief 2 teachers and a counselor 4 to 6 weeks ahead",
                    "Gửi thông tin cho 2 giáo viên và người tư vấn trước 4 đến 6 tuần",
                ),
                Step(
                    "undergrad.aid_forms",
                    "Prepare the CSS Profile or ISFAA where a school requires it",
                    "Chuẩn bị CSS Profile hoặc ISFAA nếu trường yêu cầu",
                ),
                Step(
                    "undergrad.deadlines",
                    "Add ED/EA (around Nov 1-15) and RD (around Jan 1-15) dates to your calendar",
                    "Thêm hạn ED/EA (khoảng 1-15/11) và RD (khoảng 1-15/1) vào lịch",
                    "/scholarships",
                ),
            ),
        ),
        Stage(
            "undergrad.decide",
            "Decide",
            "Quyết định",
            (
                Step(
                    "undergrad.compare",
                    "Compare offers on total 4-year cost, not first-year price",
                    "So sánh các thư mời theo tổng chi phí 4 năm, không chỉ năm đầu",
                ),
                Step(
                    "undergrad.visa",
                    "Deposit, then I-20, SEVIS fee and visa interview",
                    "Đặt cọc, sau đó I-20, phí SEVIS và phỏng vấn visa",
                ),
            ),
        ),
    ),
    "master": (
        Stage(
            "master.decide",
            "Decide the route",
            "Chọn hướng đi",
            (
                Step(
                    "master.route",
                    "Decide: career Master's, research Master's or PhD",
                    "Quyết định: Thạc sĩ định hướng nghề nghiệp, Thạc sĩ nghiên cứu hay Tiến sĩ",
                ),
                Step(
                    "master.funding_plan",
                    "Write a funding plan: family, loans, assistantships, scholarships",
                    "Lập kế hoạch tài chính: gia đình, khoản vay, trợ giảng/trợ lý, học bổng",
                ),
            ),
        ),
        Stage(
            "master.tests",
            "Tests",
            "Chứng chỉ",
            (
                Step(
                    "master.english",
                    "Book IELTS or TOEFL",
                    "Đăng ký thi IELTS hoặc TOEFL",
                ),
                Step(
                    "master.gre",
                    "Check the GRE policy of each program (many waive it)",
                    "Kiểm tra yêu cầu GRE của từng chương trình (nhiều nơi không bắt buộc)",
                ),
            ),
        ),
        Stage(
            "master.shortlist",
            "Shortlist",
            "Chọn trường",
            (
                Step(
                    "master.longlist",
                    "Long list of 15 programs using 6 checks: co-op/CPT, location, "
                    "professional focus, alumni, curriculum, funding",
                    "Danh sách dài 15 chương trình theo 6 tiêu chí: co-op/CPT, vị trí, "
                    "định hướng nghề nghiệp, mạng lưới cựu sinh viên, chương trình học, tài trợ",
                ),
                Step(
                    "master.tiers",
                    "Shortlist 8 to 12 programs in 3 tiers with total cost of attendance",
                    "Rút gọn còn 8 đến 12 chương trình, chia 3 nhóm, kèm tổng chi phí",
                ),
                Step(
                    "master.non_us",
                    "Add 1 to 3 funded non-US options (Erasmus Mundus, DAAD, GKS, MEXT)",
                    "Thêm 1 đến 3 lựa chọn có học bổng ngoài Mỹ (Erasmus Mundus, DAAD, GKS, MEXT)",
                    "/scholarships",
                ),
            ),
        ),
        Stage(
            "master.documents",
            "Documents",
            "Hồ sơ",
            (
                Step(
                    "master.sop",
                    "Write your own SOP, version 1 to 3 (800 to 1,000 words)",
                    "Tự viết SOP từ bản 1 đến bản 3 (800 đến 1.000 từ)",
                ),
                Step(
                    "master.cv",
                    "Update your CV (2 pages)",
                    "Cập nhật CV (2 trang)",
                    "/dashboard",
                ),
                Step(
                    "master.recommenders",
                    "Ask 3 recommenders with a 1-page brief, 4 to 6 weeks before the deadline",
                    "Nhờ 3 người viết thư giới thiệu, kèm bản tóm tắt 1 trang, "
                    "trước hạn 4 đến 6 tuần",
                ),
                Step(
                    "master.transcripts",
                    "Prepare transcripts and certified translations; check if WES is needed",
                    "Chuẩn bị bảng điểm và bản dịch công chứng; kiểm tra có cần WES không",
                ),
            ),
        ),
        Stage(
            "master.funding",
            "Funding",
            "Tài chính",
            (
                Step(
                    "master.scholarships",
                    "Start 3 scholarship applications",
                    "Bắt đầu 3 hồ sơ học bổng",
                    "/scholarships",
                ),
                Step(
                    "master.fee_waivers",
                    "Ask each program about application fee waivers",
                    "Hỏi từng chương trình về miễn phí nộp hồ sơ",
                ),
            ),
        ),
        Stage(
            "master.submit",
            "Submit",
            "Nộp hồ sơ",
            (
                Step(
                    "master.tailor",
                    "Tailor your essays for each program",
                    "Điều chỉnh bài luận cho từng chương trình",
                ),
                Step(
                    "master.submit_apps",
                    "Submit before each deadline (most are December to January)",
                    "Nộp trước từng hạn (đa số từ tháng 12 đến tháng 1)",
                ),
                Step(
                    "master.interview",
                    "Practise interviews: career story and why this program",
                    "Luyện phỏng vấn: câu chuyện nghề nghiệp và lý do chọn chương trình",
                    "/practice",
                ),
            ),
        ),
        Stage(
            "master.after",
            "Decide and prepare to go",
            "Quyết định và chuẩn bị lên đường",
            (
                Step(
                    "master.compare",
                    "Compare offers, total cost and aid",
                    "So sánh thư mời, tổng chi phí và hỗ trợ tài chính",
                ),
                Step(
                    "master.visa",
                    "I-20, SEVIS and visa interview",
                    "I-20, SEVIS và phỏng vấn visa",
                ),
            ),
        ),
    ),
    "phd": (
        Stage(
            "phd.direction",
            "Research direction",
            "Hướng nghiên cứu",
            (
                Step(
                    "phd.interest",
                    "Write 3 sentences: the problem, the method and the data or domain",
                    "Viết 3 câu: vấn đề, phương pháp và dữ liệu hoặc lĩnh vực",
                ),
                Step(
                    "phd.surveys",
                    "Read 5 recent survey papers and list 5 open problems",
                    "Đọc 5 bài tổng quan gần đây và liệt kê 5 vấn đề còn mở",
                ),
                Step(
                    "phd.paragraph",
                    "Write a 120-word research interest paragraph",
                    "Viết đoạn 120 từ về mối quan tâm nghiên cứu",
                ),
            ),
        ),
        Stage(
            "phd.advisors",
            "Advisors",
            "Giáo sư hướng dẫn",
            (
                Step(
                    "phd.longlist",
                    "Long list of 30 to 50 potential advisors",
                    "Danh sách dài 30 đến 50 giáo sư tiềm năng",
                    "/research/advisors",
                ),
                Step(
                    "phd.vet",
                    "Vet down to 10 to 15: recent papers, funding, prospective-student pages",
                    "Lọc còn 10 đến 15: bài báo gần đây, tài trợ, trang tuyển nghiên cứu sinh",
                ),
                Step(
                    "phd.read",
                    "Read 2 papers per top-10 advisor and note one question for each",
                    "Đọc 2 bài của mỗi giáo sư trong top 10 và ghi một câu hỏi cho từng bài",
                ),
            ),
        ),
        Stage(
            "phd.outreach",
            "Outreach",
            "Liên hệ giáo sư",
            (
                Step(
                    "phd.email",
                    "Write personal emails (120 to 220 words), about 5 a day, August to November",
                    "Viết email cá nhân hoá (120 đến 220 từ), khoảng 5 email mỗi ngày, "
                    "từ tháng 8 đến tháng 11",
                    "/research/outreach",
                ),
                Step(
                    "phd.followup",
                    "Follow up once after 7 to 10 days, then stop",
                    "Nhắc lại một lần sau 7 đến 10 ngày, rồi dừng",
                ),
                Step(
                    "phd.calls",
                    "Prepare advisor calls: a 60-second pitch, funding and mentoring questions",
                    "Chuẩn bị cuộc gọi: giới thiệu 60 giây, câu hỏi về tài trợ và cách hướng dẫn",
                ),
            ),
        ),
        Stage(
            "phd.documents",
            "Documents",
            "Hồ sơ",
            (
                Step(
                    "phd.sop",
                    "Write your SOP naming 2 to 3 faculty; confirm they are still there",
                    "Viết SOP nêu tên 2 đến 3 giáo sư; xác nhận họ vẫn còn ở trường",
                ),
                Step(
                    "phd.research_statement",
                    "Research statement and writing sample where required",
                    "Bài trình bày nghiên cứu và bài viết mẫu nếu được yêu cầu",
                ),
                Step(
                    "phd.citations",
                    "Check every reference before you submit",
                    "Kiểm tra mọi trích dẫn trước khi nộp",
                    "/research/citations",
                ),
                Step(
                    "phd.recommenders",
                    "Brief 3 recommenders 4 to 6 weeks ahead",
                    "Gửi thông tin cho 3 người viết thư giới thiệu trước 4 đến 6 tuần",
                ),
                Step(
                    "phd.tests",
                    "English test, and the GRE only where required",
                    "Thi tiếng Anh, và GRE chỉ khi chương trình yêu cầu",
                ),
            ),
        ),
        Stage(
            "phd.submit",
            "Submit",
            "Nộp hồ sơ",
            (
                Step(
                    "phd.programs",
                    "Shortlist 8 to 12 programs where at least 2 advisors fit",
                    "Chọn 8 đến 12 chương trình có ít nhất 2 giáo sư phù hợp",
                ),
                Step(
                    "phd.submit_apps",
                    "Submit (December 1 to 15 is common in the US)",
                    "Nộp hồ sơ (ở Mỹ thường từ 1 đến 15/12)",
                    "/scholarships",
                ),
                Step(
                    "phd.interviews",
                    "Practise faculty interviews",
                    "Luyện phỏng vấn với giáo sư",
                    "/practice",
                ),
            ),
        ),
        Stage(
            "phd.decide",
            "Decide",
            "Quyết định",
            (
                Step(
                    "phd.funding",
                    "Compare funding: stipend vs cost of living, years guaranteed, summer",
                    "So sánh tài trợ: học bổng sinh hoạt so với chi phí sống, "
                    "số năm đảm bảo, mùa hè",
                ),
                Step(
                    "phd.students",
                    "Talk to 2 current students in the lab",
                    "Trò chuyện với 2 nghiên cứu sinh hiện tại của lab",
                ),
                Step(
                    "phd.visa",
                    "I-20, SEVIS and visa interview",
                    "I-20, SEVIS và phỏng vấn visa",
                ),
            ),
        ),
    ),
    "ai_skills": (
        Stage(
            "ai.week1",
            "7-day starter",
            "Khởi động 7 ngày",
            (
                Step(
                    "ai.day1",
                    "What AI is good and bad at",
                    "AI giỏi gì, dở gì",
                    "/learn/ai-work",
                ),
                Step(
                    "ai.day2",
                    "The 6-part prompt formula",
                    "Công thức prompt 6 phần",
                    "/learn/ai-work",
                ),
                Step(
                    "ai.day3",
                    "Verify before you trust",
                    "Kiểm chứng trước khi tin",
                    "/learn/ai-work",
                ),
                Step(
                    "ai.day4",
                    "Emails and documents",
                    "Email và tài liệu",
                    "/learn/ai-work",
                ),
                Step(
                    "ai.day5",
                    "Read fast, learn deeply",
                    "Đọc nhanh, học sâu",
                    "/learn/ai-work",
                ),
                Step(
                    "ai.day6",
                    "Spreadsheets and numbers",
                    "Bảng tính và số liệu",
                    "/learn/ai-work",
                ),
                Step(
                    "ai.day7",
                    "Privacy and rules",
                    "Quyền riêng tư và quy định",
                    "/learn/ai-work",
                ),
            ),
        ),
        Stage(
            "ai.capstone",
            "Your own workflow",
            "Quy trình của riêng bạn",
            (
                Step(
                    "ai.task",
                    "Pick one task you repeat every week",
                    "Chọn một việc bạn lặp lại mỗi tuần",
                ),
                Step(
                    "ai.baseline",
                    "Measure how long it takes today",
                    "Đo thời gian bạn đang mất cho việc đó",
                ),
                Step(
                    "ai.workflow",
                    "Design the workflow: steps, prompts and tools",
                    "Thiết kế quy trình: các bước, prompt và công cụ",
                ),
                Step(
                    "ai.verify",
                    "Keep a log of what you checked and how",
                    "Ghi lại bạn đã kiểm chứng gì và bằng cách nào",
                ),
                Step(
                    "ai.result",
                    "Measure the time saved and the quality change",
                    "Đo thời gian tiết kiệm được và chất lượng thay đổi",
                ),
            ),
        ),
    ),
}

STEP_KEYS: dict[str, tuple[str, ...]] = {
    goal: tuple(step.key for stage in stages for step in stage.steps)
    for goal, stages in PLANS.items()
}


# ── Profile ─────────────────────────────────────────────────────────────────


def may_be_minor(birth_year: int, today: date) -> bool:
    # Only the year is known, so anyone who could still be 17 counts as a minor.
    return today.year - birth_year <= ADULT_AGE


def minors_allowed() -> bool:
    return bool(get_settings().allow_minors)


def blocked_minor(row: JourneyProfile | None) -> bool:
    return row is not None and row.is_minor and not minors_allowed()


async def minor_locked(db: AsyncSession, row: JourneyProfile | None) -> bool:
    """A minor's journey data is processed only while minors are enabled AND a verified guardian
    link with both consents is active; the setting alone never authorizes it."""
    if row is None or not row.is_minor:
        return False
    return not (minors_allowed() and await guardian.has_active_link(db, row.user_id))


def profile_out(row: JourneyProfile) -> dict[str, Any]:
    if blocked_minor(row):
        return {"birth_year": row.birth_year, "is_minor": True}
    return {
        "birth_year": row.birth_year,
        "is_minor": row.is_minor,
        "goal": row.goal,
        "stage": row.stage,
        "target_countries": list(row.target_countries or []),
        "intake_term": row.intake_term,
        "fields": list(row.fields or []),
        "budget_band": row.budget_band,
        "completed_steps": list(row.completed_steps or []),
        "has_calendar_token": row.calendar_token_hash is not None,
    }


def _clear_to_minor(row: JourneyProfile, birth_year: int) -> None:
    row.birth_year = birth_year
    row.is_minor = True
    row.goal = None
    row.stage = None
    row.target_countries = []
    row.intake_term = None
    row.fields = []
    row.budget_band = None
    row.completed_steps = []
    row.calendar_token_hash = None


async def has_consent(db: AsyncSession, user_id: uuid.UUID) -> bool:
    return await consents.active_consent(db, user_id, ConsentPurpose.journey_profile) is not None


async def save_profile(
    db: AsyncSession,
    user: User,
    body: JourneyProfileIn,
    *,
    today: date,
    ip: str | None = None,
    user_agent: str | None = None,
) -> JourneyProfile:
    """Apply the minor gate first, then the consent gate, then the partial update."""
    existing = await db.get(JourneyProfile, user.id)
    extra = body.model_fields_set - {"birth_year", "consent"}

    if await minor_locked(db, existing):
        assert existing is not None
        if body.birth_year != existing.birth_year or extra:
            raise HTTPException(403, MINOR_BLOCKED)
        return existing

    minor = may_be_minor(body.birth_year, today)
    if minor and not (minors_allowed() and await guardian.has_active_link(db, user.id)):
        row = existing or JourneyProfile(user_id=user.id)
        _clear_to_minor(row, body.birth_year)
        if existing is None:
            db.add(row)
        await db.commit()
        if extra:
            raise HTTPException(403, MINOR_BLOCKED)
        return row

    data = body.model_dump(exclude_unset=True, exclude={"birth_year", "consent"})
    goal = data.get("goal", existing.goal if existing else None)
    if goal is None:
        raise HTTPException(422, "goal_required")

    await consents.ensure_signup_consents(db, user)
    if body.consent:
        await consents.grant(
            db, user.id, ConsentPurpose.journey_profile, ip=ip, user_agent=user_agent
        )
    elif not await has_consent(db, user.id):
        raise HTTPException(403, CONSENT_REQUIRED)

    row = existing or JourneyProfile(user_id=user.id)
    row.birth_year = body.birth_year
    row.is_minor = minor
    for name, value in data.items():
        if name in ("target_countries", "fields") and value is None:
            value = []
        setattr(row, name, value)
    if existing is None:
        if row.completed_steps is None:
            row.completed_steps = []
        db.add(row)
    await db.commit()
    return row


async def writable_profile(db: AsyncSession, user: User) -> JourneyProfile:
    """The caller's adult, consented profile, or the matching 404/403."""
    row = await db.get(JourneyProfile, user.id)
    if row is None:
        raise HTTPException(404, PROFILE_MISSING)
    if await minor_locked(db, row):
        raise HTTPException(403, MINOR_BLOCKED)
    if not await has_consent(db, user.id):
        raise HTTPException(403, CONSENT_REQUIRED)
    return row


# ── Plan ────────────────────────────────────────────────────────────────────


def _plan_stages(goal: str | None, done: set[str]) -> list[dict[str, Any]]:
    return [
        {
            "key": stage.key,
            "title": {"en": stage.en, "vi": stage.vi},
            "steps": [
                {
                    "key": step.key,
                    "title": {"en": step.en, "vi": step.vi},
                    "href": step.href,
                    "done": step.key in done,
                }
                for step in stage.steps
            ],
        }
        for stage in PLANS.get(goal or "", ())
    ]


async def build_plan(db: AsyncSession, user: User, today: date) -> dict[str, Any]:
    row = await db.get(JourneyProfile, user.id)
    goal = None if row is None or blocked_minor(row) else row.goal
    keys = STEP_KEYS.get(goal or "", ())
    done = set(row.completed_steps or []) & set(keys) if row is not None and goal else set()
    stages = _plan_stages(goal, done)
    next_actions = [step for stage in stages for step in stage["steps"] if not step["done"]][:3]

    deadlines: list[catalog.CalendarItem] = []
    source = None
    level = _GOAL_LEVEL.get(goal or "")
    if level:
        end = today + timedelta(days=DEADLINE_WINDOW_DAYS)
        deadlines = await catalog.load_user_calendar(db, user.id, today, end)
        source = "shortlist"
        if not deadlines:
            general = await catalog.load_calendar(db, today, end)
            deadlines = [i for i in general if not i.levels or level in i.levels]
            source = "general"
    return {
        "version": PLAN_VERSION,
        "goal": goal,
        "stages": stages,
        "completed_steps": sorted(done),
        "next_actions": next_actions,
        "deadlines": [i.out() for i in deadlines[:PLAN_DEADLINE_LIMIT]],
        "deadlines_source": source,
    }


async def set_step(db: AsyncSession, user: User, key: str, done: bool) -> list[str]:
    row = await writable_profile(db, user)
    if key not in STEP_KEYS.get(row.goal or "", ()):
        raise HTTPException(404, "unknown_step")
    steps = [s for s in (row.completed_steps or []) if s != key]
    if done:
        steps.append(key)
    row.completed_steps = steps
    await db.commit()
    return steps


# ── Calendar feed token ─────────────────────────────────────────────────────


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def issue_calendar_token(db: AsyncSession, user: User) -> str:
    """A fresh feed token; only its hash is stored, so issuing again revokes the old link."""
    row = await writable_profile(db, user)
    token = secrets.token_urlsafe(32)
    row.calendar_token_hash = hash_token(token)
    await db.commit()
    return token


async def profile_for_calendar_token(db: AsyncSession, token: str) -> JourneyProfile | None:
    if not _TOKEN_RE.match(token):
        return None
    digest = hash_token(token)
    result = await db.execute(
        select(JourneyProfile).where(JourneyProfile.calendar_token_hash == digest)
    )
    row = result.scalar_one_or_none()
    if row is None or not row.calendar_token_hash:
        return None
    if not hmac.compare_digest(row.calendar_token_hash, digest) or blocked_minor(row):
        return None
    if not await has_consent(db, row.user_id):
        return None
    return row


# ── Waitlist ────────────────────────────────────────────────────────────────


async def add_to_waitlist(db: AsyncSession, body: WaitlistIn, user: User | None) -> None:
    """Idempotent per (lower(email), pillar); a repeat signup changes nothing."""
    await db.execute(
        pg_insert(JourneyWaitlist)
        .values(
            email=body.email,
            pillar=body.pillar,
            role=body.role,
            is_adult_confirmed=True,
            consent_version=WAITLIST_CONSENT_VERSION,
            locale=body.locale,
            source=body.source,
            user_id=user.id if user else None,
        )
        .on_conflict_do_nothing()
    )
    await db.commit()


async def waitlist_summary(db: AsyncSession) -> dict[str, Any]:
    result = await db.execute(
        select(JourneyWaitlist.pillar, JourneyWaitlist.role, func.count())
        .group_by(JourneyWaitlist.pillar, JourneyWaitlist.role)
        .order_by(JourneyWaitlist.pillar, JourneyWaitlist.role)
    )
    by_pillar: dict[str, dict[str, int]] = {}
    total = 0
    for pillar, role, count in result.all():
        entry = by_pillar.setdefault(pillar, {"student": 0, "parent": 0, "total": 0})
        entry[role] = entry.get(role, 0) + int(count)
        entry["total"] += int(count)
        total += int(count)
    return {"total": total, "by_pillar": by_pillar}
