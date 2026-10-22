"""
Learning service — CRUD for learning content, progress tracking, practice problems,
and company guides.
"""

import json
import logging
import uuid
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import ColumnElement, String, and_, cast, func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.learning import (
    CompanyGuide,
    LearningLesson,
    LearningModule,
    LearningTrack,
    PracticeProblem,
    PracticeSubmission,
    UserProgress,
)
from app.models.user import PRO_TIERS, CareerTrack, User
from app.models.user_role import Role
from app.schemas.learning import (
    CompanyGuideRead,
    LearningLessonRead,
    LearningLessonSummary,
    LearningModuleRead,
    LearningTrackRead,
    PracticeProblemRead,
    TrackDetailRead,
    TrackProgress,
    UserProgressSummary,
)
from app.services import grading, solution_reveals
from app.services.ai_gate import charge_ai_feature, refund_credits
from app.services.course_entitlements import has_track_access
from app.services.entitlements import exposure_clause
from app.services.features import Pillar, enabled_for
from app.services.grading.adapter import MAX_ANSWER_CHARS
from app.services.grading.schemas import (
    CourseProblemDetail,
    CriterionScoreRead,
    GradedSubmissionRead,
    RubricGradeRead,
    RubricInfo,
)
from app.services.publication import published
from app.services.roles import bypasses_limits, has_role
from app.services.solutions import PRACTICE_PROBLEMS, solution_for

logger = logging.getLogger(__name__)

_FREE_PRACTICE_LIMIT = 3  # submissions per day for free-tier users


class CourseTrackDetailRead(TrackDetailRead):
    # Whether the caller can open this track's non-free lessons (Pro tier or an entitlement).
    has_access: bool = False


_PILLAR_TRACKS: dict[CareerTrack, Pillar] = {
    CareerTrack.ai_work: "ai_work",
    CareerTrack.grad_admissions: "applications",
    CareerTrack.undergrad_admissions: "undergrad",
}


def hidden_career_tracks(user: User) -> list[CareerTrack]:
    """Course tracks of a study-abroad pillar that is off for ``user`` (served as not found)."""
    return [track for track, pillar in _PILLAR_TRACKS.items() if not enabled_for(user, pillar)]


def visible_tracks(user: User) -> list[ColumnElement[bool]]:
    """Filters for LearningTrack rows; empty while every pillar track is visible."""
    hidden = hidden_career_tracks(user)
    return [LearningTrack.career_track.not_in(hidden)] if hidden else []


def problem_visibility(user: User) -> ColumnElement[bool]:
    """The question-bank exposure share, plus the AI@Work course labs.

    Course labs are exempt from the exposure share (a course must show all of its labs).
    Problems of every pillar track that is off for the caller are hidden entirely.
    """
    visible: ColumnElement[bool] = and_(exposure_clause(user, "practice_problems"))
    if enabled_for(user, "ai_work"):
        course_tracks = select(LearningTrack.id).where(
            LearningTrack.career_track == CareerTrack.ai_work
        )
        visible = or_(
            visible,
            and_(published(PracticeProblem), PracticeProblem.track_id.in_(course_tracks)),
        )
    hidden = hidden_career_tracks(user)
    if hidden:
        hidden_tracks = select(LearningTrack.id).where(LearningTrack.career_track.in_(hidden))
        visible = and_(visible, PracticeProblem.track_id.not_in(hidden_tracks))
    return visible


def problem_order_clause(order: str, seed: str | None = None):
    """Ordering for the practice library.

    ``default`` sorts oldest first with the primary key as a tiebreaker.
    ``created_at`` is a ``now()`` server default, and PostgreSQL's ``now()`` is
    the transaction start time, so a bulk seed writes thousands of rows sharing
    one timestamp. Ordering by the timestamp alone leaves the order inside those
    groups up to the heap, which changes as rows are updated or vacuumed.

    ``random`` sorts by a hash of the row id and the caller's seed. Hashing
    rather than ``ORDER BY random()`` means one seed yields one stable order, so
    a refetch or a cache revalidation does not reshuffle the list under someone
    mid-problem, while a fresh seed yields a genuinely different order.
    """
    if order == "random":
        return (func.md5(cast(PracticeProblem.id, String) + literal(seed or "")),)
    return (PracticeProblem.created_at, PracticeProblem.id)


class LearningService:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    # ── Tracks ──────────────────────────────────────────────────────────────

    async def list_tracks(self, user: User) -> list[LearningTrackRead]:
        result = await self._db.execute(
            select(LearningTrack)
            .where(LearningTrack.is_active == True, *visible_tracks(user))  # noqa: E712
            .order_by(LearningTrack.order)
        )
        tracks = result.scalars().all()

        # All four learning areas are shown to every user; the /learn page groups
        # them into Software, Coding, Data, and Finance sections client-side.
        return [await self._enrich_track(t, user) for t in tracks]

    async def get_track(self, slug: str, user: User) -> CourseTrackDetailRead | None:
        result = await self._db.execute(
            select(LearningTrack).where(LearningTrack.slug == slug, *visible_tracks(user))
        )
        track = result.scalar_one_or_none()
        if not track:
            return None

        # Fetch modules with lessons
        mods_result = await self._db.execute(
            select(LearningModule)
            .where(LearningModule.track_id == track.id)
            .order_by(LearningModule.order)
        )
        modules = mods_result.scalars().all()

        module_reads = []
        total_completed = 0
        total_lessons = 0

        for mod in modules:
            lessons_result = await self._db.execute(
                select(LearningLesson)
                .where(LearningLesson.module_id == mod.id, published(LearningLesson))
                .order_by(LearningLesson.order)
            )
            lessons = lessons_result.scalars().all()

            lesson_summaries = []
            for les in lessons:
                is_completed = await self._is_lesson_completed(user.id, les.id)
                lesson_summaries.append(
                    LearningLessonSummary(
                        id=les.id,
                        module_id=les.module_id,
                        title=les.title,
                        slug=les.slug,
                        order=les.order,
                        is_free=les.is_free,
                        estimated_minutes=les.estimated_minutes,
                        is_completed=is_completed,
                    )
                )
                total_lessons += 1
                if is_completed:
                    total_completed += 1

            module_reads.append(
                LearningModuleRead(
                    id=mod.id,
                    track_id=mod.track_id,
                    title=mod.title,
                    slug=mod.slug,
                    description=mod.description,
                    order=mod.order,
                    is_free=mod.is_free,
                    estimated_minutes=mod.estimated_minutes,
                    lessons=lesson_summaries,
                )
            )

        enriched = await self._enrich_track(track, user)
        enriched_dict = enriched.model_dump()
        # Don't pass completed_lessons/total_lessons twice — we compute them below
        enriched_dict.pop("completed_lessons", None)
        enriched_dict.pop("total_lessons", None)
        return CourseTrackDetailRead(
            **enriched_dict,
            modules=module_reads,
            completed_lessons=total_completed,
            total_lessons=total_lessons,
            has_access=await has_track_access(self._db, user, track),
        )

    # ── Modules ─────────────────────────────────────────────────────────────

    async def get_module(self, slug: str, user: User) -> LearningModuleRead | None:
        result = await self._db.execute(
            select(LearningModule)
            .join(LearningTrack, LearningTrack.id == LearningModule.track_id)
            .where(LearningModule.slug == slug, *visible_tracks(user))
        )
        mod = result.scalar_one_or_none()
        if not mod:
            return None

        lessons_result = await self._db.execute(
            select(LearningLesson)
            .where(LearningLesson.module_id == mod.id, published(LearningLesson))
            .order_by(LearningLesson.order)
        )
        lessons = lessons_result.scalars().all()

        lesson_summaries = []
        for les in lessons:
            is_completed = await self._is_lesson_completed(user.id, les.id)
            lesson_summaries.append(
                LearningLessonSummary(
                    id=les.id,
                    module_id=les.module_id,
                    title=les.title,
                    slug=les.slug,
                    order=les.order,
                    is_free=les.is_free,
                    estimated_minutes=les.estimated_minutes,
                    is_completed=is_completed,
                )
            )

        return LearningModuleRead(
            id=mod.id,
            track_id=mod.track_id,
            title=mod.title,
            slug=mod.slug,
            description=mod.description,
            order=mod.order,
            is_free=mod.is_free,
            estimated_minutes=mod.estimated_minutes,
            lessons=lesson_summaries,
        )

    # ── Lessons ─────────────────────────────────────────────────────────────

    async def get_lesson(
        self, slug: str, user: User, module_slug: str | None = None
    ) -> LearningLessonRead | None:
        print(f"DEBUG: LearningService.get_lesson slug={slug}, module_slug={module_slug}")
        # Use first() instead of scalar_one_or_none() to avoid crashes if slugs aren't unique across tracks
        stmt = (
            select(LearningLesson, LearningTrack)
            .join(LearningModule, LearningModule.id == LearningLesson.module_id)
            .join(LearningTrack, LearningTrack.id == LearningModule.track_id)
            .where(LearningLesson.slug == slug, published(LearningLesson), *visible_tracks(user))
        )

        if module_slug:
            stmt = stmt.where(LearningModule.slug == module_slug)

        result = await self._db.execute(stmt)
        row = result.first()
        if not row:
            return None
        lesson, track = row

        # Gate non-free lessons behind a Pro/Pathwise tier or an entitlement for this track
        if not await has_track_access(self._db, user, track, is_free=lesson.is_free):
            raise HTTPException(
                status_code=402,
                detail={
                    "error": "premium_content",
                    "message": "This lesson requires a Pro subscription or Pathwise membership.",
                },
            )

        is_completed = await self._is_lesson_completed(user.id, lesson.id)

        return LearningLessonRead(
            id=lesson.id,
            module_id=lesson.module_id,
            title=lesson.title,
            slug=lesson.slug,
            order=lesson.order,
            is_free=lesson.is_free,
            estimated_minutes=lesson.estimated_minutes,
            content=lesson.content,
            is_completed=is_completed,
        )

    async def complete_lesson(self, slug: str, user: User) -> None:
        result = await self._db.execute(
            select(LearningLesson)
            .join(LearningModule, LearningModule.id == LearningLesson.module_id)
            .join(LearningTrack, LearningTrack.id == LearningModule.track_id)
            .where(LearningLesson.slug == slug, published(LearningLesson), *visible_tracks(user))
        )
        lesson = result.scalar_one_or_none()
        if not lesson:
            raise HTTPException(status_code=404, detail="Lesson not found")

        existing = await self._db.execute(
            select(UserProgress).where(
                UserProgress.user_id == user.id,
                UserProgress.lesson_id == lesson.id,
            )
        )
        progress = existing.scalar_one_or_none()

        if progress:
            progress.completed = True
            progress.completed_at = datetime.now(UTC)
        else:
            self._db.add(
                UserProgress(
                    user_id=user.id,
                    lesson_id=lesson.id,
                    completed=True,
                    completed_at=datetime.now(UTC),
                )
            )
        await self._db.commit()

    # ── Progress ────────────────────────────────────────────────────────────

    async def get_progress(self, user: User) -> UserProgressSummary:
        # Published lessons across the active tracks this user can see; completions count only
        # within the same set.
        lessons = select(LearningLesson.id).where(
            published(LearningLesson),
            LearningLesson.module_id.in_(
                select(LearningModule.id).where(
                    LearningModule.track_id.in_(
                        select(LearningTrack.id).where(
                            LearningTrack.is_active == True,  # noqa: E712
                            *visible_tracks(user),
                        )
                    )
                )
            ),
        )
        total_result = await self._db.execute(select(func.count()).select_from(lessons.subquery()))
        total_lessons = total_result.scalar() or 0

        completed_result = await self._db.execute(
            select(func.count(UserProgress.id)).where(
                UserProgress.user_id == user.id,
                UserProgress.completed == True,  # noqa: E712
                UserProgress.lesson_id.in_(lessons),
            )
        )
        completed_lessons = completed_result.scalar() or 0

        # Per-track breakdown
        tracks_result = await self._db.execute(
            select(LearningTrack).where(LearningTrack.is_active == True, *visible_tracks(user))  # noqa: E712
        )
        tracks = tracks_result.scalars().all()

        track_progresses = []
        for track in tracks:
            # Count lessons in this track
            track_lesson_count = await self._db.execute(
                select(func.count(LearningLesson.id)).where(
                    published(LearningLesson),
                    LearningLesson.module_id.in_(
                        select(LearningModule.id).where(LearningModule.track_id == track.id)
                    ),
                )
            )
            track_total = track_lesson_count.scalar() or 0

            # Count completed lessons in this track
            track_completed_count = await self._db.execute(
                select(func.count(UserProgress.id)).where(
                    UserProgress.user_id == user.id,
                    UserProgress.completed == True,  # noqa: E712
                    UserProgress.lesson_id.in_(
                        select(LearningLesson.id).where(
                            published(LearningLesson),
                            LearningLesson.module_id.in_(
                                select(LearningModule.id).where(LearningModule.track_id == track.id)
                            ),
                        )
                    ),
                )
            )
            track_completed = track_completed_count.scalar() or 0

            track_progresses.append(
                TrackProgress(
                    track_slug=track.slug,
                    track_title=track.title,
                    completed=track_completed,
                    total=track_total,
                )
            )

        pct = (completed_lessons / total_lessons * 100) if total_lessons > 0 else 0.0

        return UserProgressSummary(
            total_lessons=total_lessons,
            completed_lessons=completed_lessons,
            completion_percentage=round(pct, 1),
            tracks=track_progresses,
        )

    # ── Practice ────────────────────────────────────────────────────────────

    async def list_problems(
        self,
        user: User,
        track_slug: str | None = None,
        difficulty: str | None = None,
        order: str = "default",
        seed: str | None = None,
    ) -> list[PracticeProblemRead]:
        stmt = select(PracticeProblem).where(problem_visibility(user))

        if track_slug:
            track_result = await self._db.execute(
                select(LearningTrack.id).where(LearningTrack.slug == track_slug)
            )
            track_id = track_result.scalar_one_or_none()
            if track_id:
                stmt = stmt.where(PracticeProblem.track_id == track_id)

        if difficulty:
            from app.models.learning import DifficultyLevel

            stmt = stmt.where(PracticeProblem.difficulty == DifficultyLevel(difficulty))

        stmt = stmt.order_by(*problem_order_clause(order, seed))
        result = await self._db.execute(stmt)
        problems = result.scalars().all()

        return [PracticeProblemRead.model_validate(p) for p in problems]

    async def get_problem(self, problem_id: uuid.UUID, user: User) -> CourseProblemDetail | None:
        result = await self._db.execute(
            select(PracticeProblem).where(
                PracticeProblem.id == problem_id, problem_visibility(user)
            )
        )
        problem = result.scalar_one_or_none()
        if not problem:
            return None

        detail = CourseProblemDetail.model_validate(problem)
        if problem.rubric_id:
            rubric = grading.current_rubric(problem.rubric_id)
            detail.rubric = RubricInfo.of(rubric) if rubric else None
            track = await self._track(problem.track_id)
            if track is not None:
                detail.track_slug = track.slug
                detail.course_locked = not await has_track_access(
                    self._db, user, track, is_free=problem.is_free
                )

        # Non-Pro users reveal each solution (free daily quota, then points); free problems,
        # staff and pillar experts always see it.
        solution = await solution_for(self._db, PRACTICE_PROBLEMS, problem.id)
        if problem.solution_guide is None and solution is None:
            return detail
        revealed = (
            problem.is_free
            or user.tier in PRO_TIERS
            or bypasses_limits(user)
            or has_role(user, Role.pillar_expert)
            or bool(
                await solution_reveals.revealed_ids(self._db, user, PRACTICE_PROBLEMS, [problem.id])
            )
        )
        if revealed:
            detail.solution = solution
        else:
            detail.solution_guide = None
            detail.solution_locked = True
        detail.solution_reveal = await solution_reveals.reveal_state(self._db, user, revealed)

        return detail

    async def problem_for_submission(self, problem_id: uuid.UUID, user: User) -> PracticeProblem:
        """The problem to grade, after the free daily limit and the course access gate."""
        # Check daily limit for free users; course pass holders are not capped on its labs
        if user.tier not in PRO_TIERS:
            today_count = await self._get_today_submission_count(user.id)
            if today_count >= _FREE_PRACTICE_LIMIT and not await self._has_lab_access(
                problem_id, user
            ):
                raise HTTPException(
                    status_code=402,
                    detail={
                        "error": "daily_limit",
                        "message": f"Free tier allows {_FREE_PRACTICE_LIMIT} practice submissions per day. Upgrade to Pro for unlimited.",
                    },
                )

        # Verify problem exists
        result = await self._db.execute(
            select(PracticeProblem).where(
                PracticeProblem.id == problem_id, problem_visibility(user)
            )
        )
        problem = result.scalar_one_or_none()
        if not problem:
            raise HTTPException(status_code=404, detail="Practice problem not found")

        if problem.rubric_id and not problem.is_free:
            track = await self._track(problem.track_id)
            if track is None or not await has_track_access(self._db, user, track):
                raise HTTPException(
                    status_code=402,
                    detail={
                        "error": "course_access_required",
                        "message": "This lab is part of a course. It needs a Pro plan or the course pass.",
                    },
                )
        return problem

    async def submit_problem(
        self,
        problem_id: uuid.UUID,
        user: User,
        answer: str,
        problem: PracticeProblem | None = None,
    ) -> tuple[PracticeSubmission, str]:
        """Create submission and return (submission, system_prompt_for_ai).
        The AI feedback is streamed separately by the route handler.
        """
        if problem is None:
            problem = await self.problem_for_submission(problem_id, user)

        submission = PracticeSubmission(
            user_id=user.id,
            problem_id=problem_id,
            answer=answer,
        )
        self._db.add(submission)
        await self._db.flush()

        # Build system prompt for Claude
        track_slug = ""
        if problem.track_id:
            track_result = await self._db.execute(
                select(LearningTrack.slug).where(LearningTrack.id == problem.track_id)
            )
            track_slug = track_result.scalar_one_or_none() or ""

        system_prompt = (
            f"You are an expert interview coach evaluating a candidate's answer to "
            f"a {problem.difficulty.value} {problem.category or ''} practice problem "
            f"in the {track_slug} track.\n\n"
            f"Problem: {problem.title}\n"
            f"Description: {problem.description}\n\n"
            f"Candidate's answer:\n{answer}\n\n"
            f"Please evaluate the answer. Structure your response as JSON with these fields:\n"
            f'  {{"score": <int 1-10>, "strengths": ["...", "..."], '
            f'"improvements": ["...", "..."], "model_answer": "<brief ideal answer>"}}\n\n'
            f"Be constructive, specific, and encouraging. Focus on the most important gaps."
        )

        return submission, system_prompt

    async def submit_rubric_problem(
        self, problem: PracticeProblem, user: User, answer: str
    ) -> RubricGradeRead:
        """Grade against the problem's rubric (one rubric_grade charge) and store the result.

        Nothing is stored when grading fails; the charge is refunded.
        """
        rubric = grading.current_rubric(problem.rubric_id)
        if rubric is None:
            logger.error(
                "practice problem %s has unknown rubric_id %r", problem.id, problem.rubric_id
            )
            raise HTTPException(status_code=503, detail="Grading for this lab is unavailable.")
        answer = answer.strip()
        if not answer:
            raise HTTPException(status_code=422, detail="Write your submission first.")
        if len(answer) > MAX_ANSWER_CHARS:
            raise HTTPException(
                status_code=422,
                detail=f"Keep your submission under {MAX_ANSWER_CHARS:,} characters.",
            )

        charge = await charge_ai_feature(self._db, user, "rubric_grade", str(problem.id))
        try:
            result = await grading.grade(
                self._db,
                rubric,
                title=problem.title,
                description=problem.description,
                answer=answer,
            )
        except Exception as exc:
            logger.warning("rubric grading failed for problem %s: %s", problem.id, exc)
            await refund_credits(self._db, charge)
            raise HTTPException(
                status_code=503,
                detail="Could not grade this submission right now. You were not charged.",
            ) from exc

        submission = PracticeSubmission(
            id=uuid.uuid4(),
            user_id=user.id,
            problem_id=problem.id,
            answer=answer,
            ai_feedback=json.dumps(result.feedback(), ensure_ascii=False),
            score=result.legacy_score,
            rubric_id=rubric.rubric_id,
            rubric_version=rubric.version,
            criterion_scores=result.criterion_scores(),
            total_score=result.total,
            passed=result.passed,
        )
        self._db.add(submission)
        await self._db.commit()

        labels = {c.key: c for c in rubric.criteria}
        return RubricGradeRead(
            submission_id=submission.id,
            problem_id=problem.id,
            rubric_id=rubric.rubric_id,
            rubric_version=rubric.version,
            category=rubric.category,
            is_writing=rubric.is_writing,
            criteria=[
                CriterionScoreRead(
                    key=c.key,
                    label_en=labels[c.key].label_en,
                    label_vi=labels[c.key].label_vi,
                    max_score=c.max_score,
                    score=c.score,
                    comment=c.comment,
                )
                for c in result.criteria
            ],
            total_score=result.total,
            pass_threshold=rubric.pass_threshold,
            passed=result.passed,
            score=result.legacy_score,
            strengths=list(result.strengths),
            improvements=list(result.improvements),
        )

    async def get_submissions(self, user: User) -> list[GradedSubmissionRead]:
        result = await self._db.execute(
            select(PracticeSubmission)
            .where(PracticeSubmission.user_id == user.id)
            .order_by(PracticeSubmission.created_at.desc())
            .limit(50)
        )
        subs = result.scalars().all()
        return [GradedSubmissionRead.model_validate(s) for s in subs]

    # ── Guides ──────────────────────────────────────────────────────────────

    async def list_guides(self, company: str | None = None) -> list[CompanyGuideRead]:
        stmt = select(CompanyGuide)
        if company:
            stmt = stmt.where(CompanyGuide.company.ilike(f"%{company}%"))
        stmt = stmt.order_by(CompanyGuide.company)

        result = await self._db.execute(stmt)
        guides = result.scalars().all()
        return [CompanyGuideRead.model_validate(g) for g in guides]

    async def get_guide(self, company: str, user: User) -> CompanyGuideRead | None:
        result = await self._db.execute(
            select(CompanyGuide).where(CompanyGuide.company.ilike(company))
        )
        guide = result.scalar_one_or_none()
        if not guide:
            return None

        guide_read = CompanyGuideRead.model_validate(guide)

        if not guide.is_free and user.tier not in PRO_TIERS:
            guide_read.content = ""

        return guide_read

    # ── Private helpers ─────────────────────────────────────────────────────

    async def _enrich_track(self, track: LearningTrack, user: User) -> LearningTrackRead:
        # Count modules
        mod_count_result = await self._db.execute(
            select(func.count(LearningModule.id)).where(LearningModule.track_id == track.id)
        )
        module_count = mod_count_result.scalar() or 0

        # Count completed lessons in this track
        completed_count = 0
        total_count = 0
        if user:
            completed_result = await self._db.execute(
                select(func.count(UserProgress.id)).where(
                    UserProgress.user_id == user.id,
                    UserProgress.completed == True,  # noqa: E712
                    UserProgress.lesson_id.in_(
                        select(LearningLesson.id).where(
                            published(LearningLesson),
                            LearningLesson.module_id.in_(
                                select(LearningModule.id).where(LearningModule.track_id == track.id)
                            ),
                        )
                    ),
                )
            )
            completed_count = completed_result.scalar() or 0

            total_result = await self._db.execute(
                select(func.count(LearningLesson.id)).where(
                    published(LearningLesson),
                    LearningLesson.module_id.in_(
                        select(LearningModule.id).where(LearningModule.track_id == track.id)
                    ),
                )
            )
            total_count = total_result.scalar() or 0

        return LearningTrackRead(
            id=track.id,
            slug=track.slug,
            title=track.title,
            description=track.description,
            icon=track.icon,
            order=track.order,
            career_track=track.career_track.value,
            is_active=track.is_active,
            module_count=module_count,
            completed_lessons=completed_count,
            total_lessons=total_count,
        )

    async def _is_lesson_completed(self, user_id: uuid.UUID, lesson_id: uuid.UUID) -> bool:
        result = await self._db.execute(
            select(UserProgress).where(
                UserProgress.user_id == user_id,
                UserProgress.lesson_id == lesson_id,
                UserProgress.completed == True,  # noqa: E712
            )
        )
        return result.scalar_one_or_none() is not None

    async def _get_today_submission_count(self, user_id: uuid.UUID) -> int:
        result = await self._db.execute(
            select(func.count(PracticeSubmission.id)).where(
                PracticeSubmission.user_id == user_id,
                PracticeSubmission.created_at >= func.date_trunc("day", func.now()),
            )
        )
        return result.scalar() or 0

    async def _track(self, track_id: uuid.UUID) -> LearningTrack | None:
        result = await self._db.execute(select(LearningTrack).where(LearningTrack.id == track_id))
        return result.scalar_one_or_none()

    async def _has_lab_access(self, problem_id: uuid.UUID, user: User) -> bool:
        """True when ``problem_id`` is a rubric lab of a course the user holds a pass for."""
        result = await self._db.execute(
            select(LearningTrack)
            .join(PracticeProblem, PracticeProblem.track_id == LearningTrack.id)
            .where(PracticeProblem.id == problem_id, PracticeProblem.rubric_id.is_not(None))
        )
        track = result.scalar_one_or_none()
        return track is not None and await has_track_access(self._db, user, track)
