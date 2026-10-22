"""Response models for rubric-graded practice problems and submissions."""

import uuid

from pydantic import BaseModel

from app.schemas.learning import PracticeProblemDetail, PracticeSubmissionRead
from app.services.grading.rubrics import Rubric


class RubricCriterionInfo(BaseModel):
    key: str
    label_en: str
    label_vi: str
    max_score: int


class RubricInfo(BaseModel):
    rubric_id: str
    version: str
    category: str
    is_writing: bool
    pass_threshold: int
    criteria: list[RubricCriterionInfo]

    @classmethod
    def of(cls, rubric: Rubric) -> "RubricInfo":
        return cls(
            rubric_id=rubric.rubric_id,
            version=rubric.version,
            category=rubric.category,
            is_writing=rubric.is_writing,
            pass_threshold=rubric.pass_threshold,
            criteria=[
                RubricCriterionInfo(
                    key=c.key, label_en=c.label_en, label_vi=c.label_vi, max_score=c.weight
                )
                for c in rubric.criteria
            ],
        )


class CriterionScoreRead(RubricCriterionInfo):
    score: int
    comment: str = ""


class RubricGradeRead(BaseModel):
    submission_id: uuid.UUID
    problem_id: uuid.UUID
    rubric_id: str
    rubric_version: str
    category: str
    is_writing: bool
    criteria: list[CriterionScoreRead]
    total_score: int
    pass_threshold: int
    passed: bool
    # The legacy 1-10 practice score, derived from total_score.
    score: int
    strengths: list[str]
    improvements: list[str]


class CourseProblemDetail(PracticeProblemDetail):
    """Practice problem detail plus its grading rubric and course lock state."""

    rubric: RubricInfo | None = None
    track_slug: str | None = None
    course_locked: bool = False


class GradedSubmissionRead(PracticeSubmissionRead):
    rubric_id: str | None = None
    rubric_version: str | None = None
    criterion_scores: dict | None = None
    total_score: int | None = None
    passed: bool | None = None
