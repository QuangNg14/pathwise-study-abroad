"""Mock interview API: track cards, problems, sessions, per-phase grading, chat, report."""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.clerk import get_current_user, get_current_user_optional
from app.database import get_db
from app.models.learning import LearningTrack, PracticeProblem
from app.models.user import User
from app.rate_limit import limiter
from app.schemas.mock_interview import (
    AskInterviewerRequest,
    AskInterviewerResponse,
    CreateSessionRequest,
    InterviewSessionRead,
    PhaseAnswerRead,
    PhaseFeedback,
    PhaseRead,
    ProblemRead,
    SubmitPhaseRequest,
    TailoredGradeRequest,
    TailoredMockRequest,
    TailoredPlan,
    TrackCardRead,
)
from app.services import activity, query_cache, tailored_mock
from app.services.entitlements import exposure_clause, exposure_filter, view_key
from app.services.interview_phases import phases_for_track
from app.services.interview_service import InterviewService, track_visible
from app.services.learning_service import problem_order_clause

router = APIRouter()


# ── Track cards + problem listings (anonymous-friendly) ──────────────────────


@router.get("/tracks", response_model=list[TrackCardRead])
async def list_practice_tracks(
    user: User | None = Depends(get_current_user_optional),
    db: AsyncSession = Depends(get_db),
):
    """Return all active tracks shaped as practice cards (with problem counts and samples)."""
    return await query_cache.cached(
        ("practice_tracks", view_key(user, "practice_problems")),
        lambda: _practice_track_cards(user, db),
    )


async def _practice_track_cards(user: User | None, db: AsyncSession) -> list[TrackCardRead]:
    tracks_result = await db.execute(
        select(LearningTrack).where(LearningTrack.is_active.is_(True)).order_by(LearningTrack.order)
    )
    tracks = tracks_result.scalars().all()

    popular_slugs = {"swe-coding-patterns", "swe-system-design"}
    cards: list[TrackCardRead] = []
    for track in tracks:
        if not track_visible(track, user):
            continue
        prob_result = await db.execute(
            select(PracticeProblem)
            .where(PracticeProblem.track_id == track.id, exposure_clause(user, "practice_problems"))
            .order_by(*problem_order_clause("default"))
            .limit(8)
        )
        problems = prob_result.scalars().all()
        problem_count = (
            await db.execute(
                select(func.count())
                .select_from(PracticeProblem)
                .where(
                    PracticeProblem.track_id == track.id,
                    exposure_clause(user, "practice_problems"),
                )
            )
        ).scalar_one()
        cards.append(
            TrackCardRead(
                slug=track.slug,
                title=track.title,
                description=track.description,
                icon=track.icon,
                is_popular=track.slug in popular_slugs,
                problem_count=problem_count,
                minutes_per_problem=sum(p.minutes for p in phases_for_track(track.slug)),
                sample_problem_titles=[p.title for p in problems[:6]],
            )
        )
    return cards


@router.get("/tracks/{slug}/problems", response_model=list[ProblemRead])
async def list_track_problems(
    slug: str,
    order: Literal["default", "random"] = "default",
    seed: str | None = None,
    user: User | None = Depends(get_current_user_optional),
    db: AsyncSession = Depends(get_db),
):
    """List a track's problems.

    ``order=random`` shuffles the track so the list order stops being a memory
    cue; the rows are numbered on screen, which makes the sequence itself
    something people learn. Pass the same ``seed`` to get the same shuffle back,
    so a refetch does not reorder the list under someone, and a new seed for a
    fresh shuffle.
    """
    track = (
        await db.execute(select(LearningTrack).where(LearningTrack.slug == slug))
    ).scalar_one_or_none()
    if not track or not track_visible(track, user):
        raise HTTPException(status_code=404, detail="Track not found")
    if order == "random" and not seed:
        seed = uuid.uuid4().hex
    result = await db.execute(
        select(PracticeProblem)
        .where(PracticeProblem.track_id == track.id, exposure_clause(user, "practice_problems"))
        .order_by(*problem_order_clause(order, seed))
    )
    problems = result.scalars().all()
    return [
        ProblemRead(
            id=p.id,
            title=p.title,
            description=p.description,
            difficulty=p.difficulty.value,
            category=p.category,
            is_free=p.is_free,
        )
        for p in problems
    ]


@router.get("/tracks/{slug}/phases", response_model=list[PhaseRead])
async def list_track_phases(slug: str):
    return [
        PhaseRead(
            key=p.key,
            label=p.label,
            minutes=p.minutes,
            instructions=p.instructions,
            rubric=list(p.rubric),
        )
        for p in phases_for_track(slug)
    ]


# ── Session lifecycle (auth required) ────────────────────────────────────────


@router.post("/sessions", response_model=InterviewSessionRead)
async def create_session(
    body: CreateSessionRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    svc = InterviewService(db)
    problem_id = body.problem_id
    if problem_id is None and body.problem_slug:
        # PracticeProblem has no slug column; derive the slug from the title in SQL so the
        # lookup returns one row instead of loading the whole bank.
        slug_sql = (
            "btrim(regexp_replace(regexp_replace(lower(btrim(title)), '[^\\w\\s-]', '', 'g'), "
            "'[\\s_]+', '-', 'g'), '-')"
        )
        exposure, exposure_params = exposure_filter(user, "practice_problems")
        problem_id = (
            await db.execute(
                text(
                    f"SELECT id FROM practice_problems WHERE {slug_sql} = :slug AND {exposure} "
                    "ORDER BY id LIMIT 1"
                ),
                {"slug": body.problem_slug.lower(), **exposure_params},
            )
        ).scalar()
        if problem_id is None:
            raise HTTPException(404, f"Problem {body.problem_slug} not found")
    if problem_id is None:
        raise HTTPException(422, "Either problem_id or problem_slug is required")
    return await svc.create_session(user, problem_id)


@router.get("/sessions", response_model=list[InterviewSessionRead])
async def list_sessions(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await InterviewService(db).list_user_sessions(user)


@router.get("/sessions/{session_id}", response_model=InterviewSessionRead)
async def get_session(
    session_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await InterviewService(db).get_session(session_id, user)


@router.post("/sessions/{session_id}/phases/{phase_key}/submit", response_model=PhaseAnswerRead)
@limiter.limit("15/minute")
async def submit_phase(
    request: Request,
    session_id: uuid.UUID,
    phase_key: str,
    body: SubmitPhaseRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await InterviewService(db).submit_phase(session_id, phase_key, body.answer, user)


@router.post("/sessions/{session_id}/ask", response_model=AskInterviewerResponse)
@limiter.limit("20/minute")
async def ask_interviewer(
    request: Request,
    session_id: uuid.UUID,
    body: AskInterviewerRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    reply = await InterviewService(db).ask_interviewer(
        session_id, body.message, body.phase_key, user
    )
    return AskInterviewerResponse(reply=reply)


@router.post("/sessions/{session_id}/complete", response_model=InterviewSessionRead)
async def complete_session(
    session_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    session = await InterviewService(db).complete_session(session_id, user)
    await activity.record(user.id, "mock")
    return session


# ── Tailored mock: questions from a job description + resume (stateless) ─────


@router.post("/tailored", response_model=TailoredPlan)
@limiter.limit("10/hour")
async def create_tailored_plan(
    request: Request,
    body: TailoredMockRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await tailored_mock.generate_plan(
        db, user, body.job_description, body.resume_id, body.question_count
    )


@router.post("/tailored/grade", response_model=PhaseFeedback)
@limiter.limit("15/minute")
async def grade_tailored_answer(
    request: Request,
    body: TailoredGradeRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await tailored_mock.grade_answer(
        db,
        user,
        job_description=body.job_description,
        question=body.question,
        good_answer_covers=body.good_answer_covers,
        answer=body.answer,
    )
