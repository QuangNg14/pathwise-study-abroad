# Pathwise Study Abroad

Open-source MVPs from [Pathwise Prep](https://www.pathwiseprep.com) for students planning graduate
or undergraduate study abroad, built bilingual (English and Vietnamese) from the start. Each pillar
is behind its own feature flag.

| Pillar | What it does | Main code |
|---|---|---|
| Study-abroad journey | Onboarding, a personal timeline, a parent view, and a catalog of institutions, programs and scholarships | `backend/app/services/journey.py`, `catalog.py`, `guardian.py`; `frontend/src/app/journey`, `study-abroad`, `scholarships`, `parent` |
| AI@Work | A short Vietnamese course on using AI at work, with graded labs | `backend/data/ai_work`; `frontend/src/app/learn` |
| Research / PhD | Find potential advisors from OpenAlex, Crossref, ORCID and Semantic Scholar, check citations and draft outreach | `backend/app/services/research`, `scholar`; `frontend/src/app/research` |
| Graduate applications | Application workspace: coach feedback, recommender briefs, faculty fit, funding and deadlines, with mentor review | `backend/app/services/applications`; `frontend/src/app/apply`, `mentor` |
| Undergraduate admissions | Essay coaching and a school list | `backend/app/services/admissions.py`; `frontend/src/app/admissions` |
| Graduate interview mocks | AI-graded mock interviews for PhD faculty, master's admissions and scholarship panels | `backend/app/services/interview_service.py`, `interview_phases.py`; `frontend/src/app/practice` |

## Stack

- **Backend:** FastAPI, SQLAlchemy (async), Alembic, PostgreSQL 16 with pgvector, Python 3.12+, `uv`.
- **Frontend:** Next.js, React, TypeScript, Tailwind CSS, Clerk.
- **AI:** an Anthropic-compatible chat API (DeepSeek by default, set in `backend/app/config.py`).
  Every AI call is gated by user consent and an AI-credit ledger (`backend/app/services/ai_gate.py`).

## Run it locally

Backend (from `backend/`):

```bash
cp .env.example .env            # fill in Postgres, Clerk and LLM settings
uv sync
uv run alembic upgrade head
uv run python scripts/seed_study_abroad_catalog.py --publish
uv run python scripts/seed_ai_work_track.py
uv run python scripts/seed_grad_interview_tracks.py
uv run uvicorn app.main:app --reload
```

Seeded lessons and practice prompts arrive pending behind the content review gate and stay
hidden until approved. Approve the AI@Work lessons, the AI@Work labs and the three grad mock
tracks with `scripts/review_content.py` (drop `--apply` for a dry run):

```bash
uv run python scripts/review_content.py approve learning_lessons --status pending \
  --match "slug=aiw-%" --reviewer you --apply
for category in ai_lab phd_faculty masters_admissions scholarship_panel; do
  uv run python scripts/review_content.py approve practice_problems --status pending \
    --match "category=$category" --reviewer you --apply
done
```

Frontend (from `frontend/`):

```bash
cp .env.example .env.local
npm install
npm run dev
```

## Tests

```bash
(cd backend && uv run pytest && uv run ruff check .)
(cd frontend && npm run type-check && npm run lint && npm run test:unit)
```

## Notes

- This repository is a trimmed extract of a larger private codebase. Some shared modules and
  database tables (for example billing and the interview question bank) remain because the
  pillars depend on them, but their product features are not included.
- The Alembic history is kept whole so the schema matches the models.

## License

[MIT](LICENSE)
