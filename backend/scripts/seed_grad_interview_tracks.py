"""Seed the graduate admissions mock-interview tracks (PhD faculty, Master's admissions and
scholarship panel) with their practice prompts.

Idempotent: tracks are upserted by slug and prompts by (track, title). New prompts land pending;
approved ones are never overwritten (reset them with scripts/review_content.py to refresh). Run
manually against a reviewed database; deploy-dev.yml runs it on dev. The tracks only appear in
the mock-interview catalog while the "applications" pillar is enabled for the caller.

    uv run python scripts/seed_grad_interview_tracks.py
"""

import asyncio
import json
import os
import re
import sys
from urllib.parse import urlsplit, urlunsplit

import asyncpg
from dotenv import load_dotenv

from app.database_ssl import asyncpg_ssl_context

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

load_dotenv(".env")

TRACKS = [
    {
        "slug": "phd-faculty",
        "title": "PhD Faculty Interviews",
        "description": (
            "Practice the professor interview for PhD admission: a 60-second research pitch, "
            "a deep dive into one project, why this lab, and your questions on funding and "
            "mentoring."
        ),
        "order": 80,
        "problems": [
            {
                "title": "PhD faculty interview: research pitch and one project",
                "difficulty": "medium",
                "description": (
                    "You are speaking with a professor whose lab you applied to. Pitch your "
                    "research interest, walk through the project you know best, explain why "
                    "this lab fits, then ask your own questions."
                ),
                "hints": [
                    "Lead with one research question, not a list of fields.",
                    "Say clearly which part of the project was yours.",
                    "Prepare one question about funding length and one about mentoring.",
                ],
            },
            {
                "title": "PhD faculty interview: changing fields",
                "difficulty": "hard",
                "description": (
                    "Your undergraduate degree is in a different field from the PhD program. "
                    "The professor wants to know why you are switching, what transfers, and "
                    "how you will close the gaps in your first year."
                ),
                "hints": [
                    "Name the specific skills that transfer and show evidence for each.",
                    "Be honest about the gaps and give a concrete plan to close them.",
                ],
            },
            {
                "title": "PhD faculty interview: a project that did not work",
                "difficulty": "medium",
                "description": (
                    "The professor asks about a research project that failed or stalled. "
                    "Explain what you tried, how you knew it was not working, and what you "
                    "changed afterwards."
                ),
                "hints": [
                    "Describe the evidence that told you the approach was failing.",
                    "End with what you now do differently.",
                ],
            },
        ],
    },
    {
        "slug": "masters-admissions",
        "title": "Master's Admissions Interviews",
        "description": (
            "Practice the Master's admissions interview: your career story, why this program, "
            "a technical explanation from your background, and your questions."
        ),
        "order": 81,
        "problems": [
            {
                "title": "Master's interview: professional program in computing",
                "difficulty": "easy",
                "description": (
                    "An admissions officer for a professional Master's in computer science asks "
                    "about your background, your career goal and why this program."
                ),
                "hints": [
                    "Keep the career story under two minutes.",
                    "Name two courses or projects in the program that serve your goal.",
                ],
            },
            {
                "title": "Master's interview: career switcher",
                "difficulty": "medium",
                "description": (
                    "You have worked for a few years in another field and want to switch "
                    "through a Master's degree. The interviewer tests your motivation and your "
                    "readiness for the coursework."
                ),
                "hints": [
                    "Show what you have already done to prepare, such as courses or projects.",
                    "Explain why a degree rather than self-study.",
                ],
            },
            {
                "title": "Master's interview: data science program",
                "difficulty": "medium",
                "description": (
                    "A faculty member on a data science admissions committee asks you to "
                    "explain a project that used data and to defend one modelling decision."
                ),
                "hints": [
                    "Explain the question the data answered before the method.",
                    "Be ready to say what you would do with more time or data.",
                ],
            },
        ],
    },
    {
        "slug": "scholarship-panel",
        "title": "Scholarship Panel Interviews",
        "description": (
            "Practice the panel interview for government and university scholarships such as "
            "Fulbright, Chevening or Australia Awards: leadership evidence, your study plan "
            "and your impact plan at home."
        ),
        "order": 82,
        "problems": [
            {
                "title": "Scholarship panel: leadership and study plan",
                "difficulty": "medium",
                "description": (
                    "A panel of three asks about a time you led others, why you chose your "
                    "program and country, and how the degree prepares you for your goal."
                ),
                "hints": [
                    "Pick a leadership story where you acted without a formal title.",
                    "Tie the program choice to specific courses or research.",
                ],
            },
            {
                "title": "Scholarship panel: impact plan after you return",
                "difficulty": "hard",
                "description": (
                    "The panel focuses on what you will do after the degree: the problem you "
                    "want to work on at home, the role or organisation, and your first steps."
                ),
                "hints": [
                    "Name who the problem affects and how you would measure progress.",
                    "Describe the first year after returning, not only the long-term vision.",
                ],
            },
            {
                "title": "Scholarship panel: challenge questions",
                "difficulty": "hard",
                "description": (
                    "The panel challenges your plan: what if you cannot find the job you "
                    "describe, or the program does not admit you. Answer calmly and concretely."
                ),
                "hints": [
                    "Acknowledge the risk before answering it.",
                    "Give a realistic fallback plan.",
                ],
            },
        ],
    },
]


async def _seed_track(conn: asyncpg.Connection, track: dict) -> int:
    track_id = await conn.fetchval(
        """
        INSERT INTO learning_tracks (slug, title, description, icon, "order", career_track, is_active)
        VALUES ($1, $2, $3, NULL, $4, 'grad_admissions', true)
        ON CONFLICT (slug) DO UPDATE SET
          title = EXCLUDED.title, description = EXCLUDED.description,
          "order" = EXCLUDED."order", career_track = 'grad_admissions'
        RETURNING id
        """,
        track["slug"],
        track["title"],
        track["description"],
        track["order"],
    )
    for problem in track["problems"]:
        existing = await conn.fetchval(
            "SELECT id FROM practice_problems WHERE track_id = $1 AND title = $2 LIMIT 1 FOR UPDATE",
            track_id,
            problem["title"],
        )
        args = (
            problem["description"],
            problem["difficulty"],
            track["slug"].replace("-", "_"),
            json.dumps(problem["hints"]),
        )
        if existing:
            await conn.execute(
                """
                UPDATE practice_problems
                SET description = $2, difficulty = $3::difficulty_level, category = $4,
                    hints = $5::jsonb, is_free = true
                WHERE id = $1 AND review_status <> 'approved'
                """,
                existing,
                *args,
            )
        else:
            await conn.execute(
                """
                INSERT INTO practice_problems
                  (track_id, title, description, difficulty, category, hints, is_free,
                   content_origin)
                VALUES ($1, $2, $3, $4::difficulty_level, $5, $6::jsonb, true, 'original')
                """,
                track_id,
                problem["title"],
                *args,
            )
    return len(track["problems"])


async def main() -> None:
    raw = re.sub(r"^postgresql\+\w+://", "postgresql://", os.environ["DATABASE_URL_DIRECT"])
    parts = urlsplit(raw)
    dsn = urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
    # DATABASE_SSL=false (local Postgres without TLS) connects in plain text, as the app does.
    use_ssl = os.environ.get("DATABASE_SSL", "true").strip().lower() not in {
        "0",
        "false",
        "no",
        "off",
    }
    ctx = asyncpg_ssl_context(os.environ.get("DATABASE_SSL_ROOT_CERT", "")) if use_ssl else False
    conn = await asyncpg.connect(dsn, ssl=ctx, timeout=60)
    try:
        async with conn.transaction():
            for track in TRACKS:
                count = await _seed_track(conn, track)
                print(f"{track['slug']}: {count} prompts")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
