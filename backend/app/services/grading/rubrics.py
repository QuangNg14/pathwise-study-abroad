"""Versioned grading rubrics for category-specific practice grading adapters.

A rubric's criteria weights are the maximum points per criterion and sum to 100, so the
total is the sum of the criterion scores. A submission stores the rubric id and version it
was graded against; a wording or weight change ships as a new version and old submissions
keep resolving against the version they were graded with.
"""

from dataclasses import dataclass
from typing import Literal

RubricCategory = Literal["ai_lab", "writing"]


@dataclass(frozen=True)
class Criterion:
    key: str
    weight: int
    label_en: str
    label_vi: str
    guidance: str


@dataclass(frozen=True)
class Rubric:
    rubric_id: str
    version: str
    category: RubricCategory
    pass_threshold: int
    criteria: tuple[Criterion, ...]

    @property
    def is_writing(self) -> bool:
        """Application-writing rubrics: feedback only, never a model answer or rewritten text."""
        return self.category == "writing"

    @property
    def max_total(self) -> int:
        return sum(c.weight for c in self.criteria)


AI_WORK_LAB_V1 = Rubric(
    rubric_id="ai_work_lab",
    version="1.0",
    category="ai_lab",
    pass_threshold=70,
    criteria=(
        Criterion(
            "task_framing",
            20,
            "Task framing and prompt quality",
            "Đặt vấn đề và chất lượng prompt",
            "The prompt states the goal, audience, context, constraints and output format; "
            "the learner explains why the prompt is shaped that way.",
        ),
        Criterion(
            "verification",
            25,
            "Verification against sources",
            "Kiểm chứng kết quả với nguồn",
            "The learner checked the AI output against primary sources or a manual "
            "calculation, names what was checked and how, and records what was wrong or fixed.",
        ),
        Criterion(
            "privacy",
            15,
            "Data privacy hygiene",
            "Bảo vệ dữ liệu và quy định",
            "No confidential, personal or third-party data was pasted; data was anonymized or "
            "replaced with placeholders; school or company AI policy is respected.",
        ),
        Criterion(
            "artifact",
            25,
            "Usefulness of the final artifact",
            "Giá trị của sản phẩm cuối",
            "The final artifact is accurate, fit for its stated audience and ready to use "
            "without further cleanup.",
        ),
        Criterion(
            "reflection",
            15,
            "Reflection",
            "Rút kinh nghiệm",
            "The learner names what the AI did well, what it got wrong and what they will "
            "change next time.",
        ),
    ),
)

SOP_DRILL_V1 = Rubric(
    rubric_id="sop_drill",
    version="1.0",
    category="writing",
    pass_threshold=70,
    criteria=(
        Criterion(
            "goal_clarity",
            20,
            "Clarity of academic or professional goal",
            "Mục tiêu học tập hoặc nghề nghiệp rõ ràng",
            "A specific goal and the question or problem the writer wants to work on.",
        ),
        Criterion(
            "evidence",
            25,
            "Evidence from experience",
            "Bằng chứng từ trải nghiệm",
            "Concrete experiences with the writer's own role, actions and results.",
        ),
        Criterion(
            "program_fit",
            20,
            "Fit with the program",
            "Mức độ phù hợp với chương trình",
            "Specific, accurate reasons this program or group fits the goal.",
        ),
        Criterion(
            "structure",
            20,
            "Structure and flow",
            "Bố cục và mạch văn",
            "Logical order, clear paragraphs and transitions, within the word limit.",
        ),
        Criterion(
            "voice",
            15,
            "Authentic voice",
            "Giọng văn của chính bạn",
            "Reads as the writer's own words; avoids cliches and generic claims.",
        ),
    ),
)

EMAIL_DRILL_V1 = Rubric(
    rubric_id="email_drill",
    version="1.0",
    category="writing",
    pass_threshold=70,
    criteria=(
        Criterion(
            "purpose",
            20,
            "Clear purpose and ask",
            "Mục đích và đề nghị rõ ràng",
            "The reader knows within the first lines who is writing and what is asked.",
        ),
        Criterion(
            "personalization",
            25,
            "Specific, accurate personalization",
            "Cá nhân hóa cụ thể, chính xác",
            "References the recipient's actual work or context accurately and specifically.",
        ),
        Criterion(
            "concision",
            20,
            "Concision",
            "Ngắn gọn",
            "Short, scannable, no filler; fits on one screen.",
        ),
        Criterion(
            "tone",
            20,
            "Professional tone",
            "Giọng văn chuyên nghiệp",
            "Polite, respectful register appropriate to the recipient.",
        ),
        Criterion(
            "call_to_action",
            15,
            "Easy next step",
            "Bước tiếp theo dễ thực hiện",
            "One clear, low-effort next step for the recipient.",
        ),
    ),
)

_REGISTRY: dict[tuple[str, str], Rubric] = {
    (r.rubric_id, r.version): r for r in (AI_WORK_LAB_V1, SOP_DRILL_V1, EMAIL_DRILL_V1)
}
_CURRENT: dict[str, str] = {"ai_work_lab": "1.0", "sop_drill": "1.0", "email_drill": "1.0"}


def all_rubrics() -> list[Rubric]:
    return list(_REGISTRY.values())


def current_rubric(rubric_id: str | None) -> Rubric | None:
    """The version new submissions are graded against, or None for an unknown id."""
    version = _CURRENT.get(rubric_id or "")
    return _REGISTRY.get((rubric_id or "", version or ""))


def get_rubric(rubric_id: str | None, version: str | None) -> Rubric | None:
    return _REGISTRY.get((rubric_id or "", version or ""))
