"""
Practice API — problems and AI-evaluated submissions with SSE feedback.
"""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.feedback import strip_control_chars
from app.auth.clerk import get_current_user
from app.database import get_db
from app.models.user import User
from app.rate_limit import limiter
from app.schemas.learning import PracticeProblemRead
from app.services import activity, solution_reveals
from app.services.ai_gate import charge_ai_feature, ensure_ai_consent, refund_unless_completed
from app.services.grading.schemas import CourseProblemDetail, GradedSubmissionRead
from app.services.learning_service import LearningService
from app.services.solutions import PRACTICE_PROBLEMS

router = APIRouter()


class SubmitAnswer(BaseModel):
    answer: str


@router.get("/problems", response_model=list[PracticeProblemRead])
async def list_problems(
    track_slug: str | None = None,
    difficulty: str | None = None,
    order: Literal["default", "random"] = "default",
    seed: str | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List practice problems.

    ``order=random`` shuffles the library, which keeps study order from becoming
    a memory crutch. Pass the same ``seed`` to get the same shuffle back, so a
    refetch does not move the list under someone midway through a problem, and a
    new seed for a fresh shuffle.
    """
    if order == "random" and not seed:
        seed = uuid.uuid4().hex
    return await LearningService(db).list_problems(user, track_slug, difficulty, order, seed)


@router.get("/problems/{problem_id}", response_model=CourseProblemDetail)
async def get_problem(
    problem_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    problem = await LearningService(db).get_problem(problem_id, user)
    if not problem:
        raise HTTPException(status_code=404, detail="Problem not found")
    return problem


@router.post("/problems/{problem_id}/reveal-solution", response_model=CourseProblemDetail)
@limiter.limit("60/hour")
async def reveal_problem_solution(
    request: Request,
    problem_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Reveal this problem's solution (free daily quota, then points); returns the detail."""
    service = LearningService(db)
    problem = await service.get_problem(problem_id, user)
    if not problem:
        raise HTTPException(status_code=404, detail="Problem not found")
    if problem.solution_reveal is None:
        raise HTTPException(status_code=404, detail="This problem has no solution")
    await solution_reveals.record_reveal(db, user, PRACTICE_PROBLEMS, str(problem_id))
    return await service.get_problem(problem_id, user)


@router.post("/problems/{problem_id}/submit", response_model=None)
@limiter.limit("20/minute")
async def submit_problem(
    request: Request,
    problem_id: uuid.UUID,
    body: SubmitAnswer,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse | JSONResponse:
    """Grade an answer: SSE from the generic coach, or JSON from the problem's rubric adapter."""
    from app.services.ai_service import _stream_claude

    # Checked before the submission is stored, so a declined consent leaves nothing behind.
    await ensure_ai_consent(db, user)
    service = LearningService(db)
    problem = await service.problem_for_submission(problem_id, user)
    if problem.rubric_id is not None:
        graded = await service.submit_rubric_problem(
            problem, user, strip_control_chars(body.answer)
        )
        await activity.record(user.id, "practice")
        return JSONResponse(graded.model_dump(mode="json"))

    submission, system_prompt = await service.submit_problem(problem_id, user, body.answer, problem)
    charge = await charge_ai_feature(db, user, "practice_feedback", str(problem_id))
    await activity.record(user.id, "practice")
    stream = _stream_claude(system_prompt, db)
    return StreamingResponse(
        refund_unless_completed(stream, db, charge), media_type="text/event-stream"
    )


@router.get("/submissions", response_model=list[GradedSubmissionRead])
async def get_submissions(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await LearningService(db).get_submissions(user)
