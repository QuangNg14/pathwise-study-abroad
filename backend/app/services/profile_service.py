"""
Profile service.
Key responsibility: the PDF extraction pipeline (Step 1 + Step 2 from the design).
Claude does the heavy lifting; this service orchestrates PDF parsing → AI extraction →
DB hydration.
"""

import json
import logging
import uuid

import fitz  # PyMuPDF
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.user import User, UserProfile
from app.schemas.user import UserProfileRead, UserProfileUpdate
from app.services.ai_gate import charge_ai_feature, refund_on_error, track_anthropic_usage
from app.services.llm_client import anthropic_client

logger = logging.getLogger(__name__)
settings = get_settings()

_EXTRACTION_PROMPT = """
Extract structured data from this resume text and return ONLY valid JSON.
No markdown, no prose — just the JSON object.

Required schema:
{
  "full_name": "string",
  "current_role": "string | null",
  "years_experience": "integer | null",
  "career_track": "swe_data | finance | undetected",
  "target_roles": ["string"],
  "education": [
    {
      "institution": "string",
      "degree": "string",
      "field_of_study": "string | null",
      "graduation_date": "string | null",
      "gpa": "float | null"
    }
  ],
  "skills": ["string"],
  "background_summary": "2-3 sentence narrative of the candidate's engineering identity",
  "extracted_experiences": ["role + company + timeframe as single strings"],
  "inferred_strengths": ["specific technical strength strings"],
  "inferred_gaps": ["specific gap strings, e.g. 'no CI/CD experience', 'no cloud certifications']
}

Resume text:
"""


class ProfileService:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def get_or_create(self, user_id: uuid.UUID) -> UserProfileRead:
        result = await self._db.execute(select(UserProfile).where(UserProfile.user_id == user_id))
        profile = result.scalar_one_or_none()

        if not profile:
            profile = UserProfile(user_id=user_id)
            self._db.add(profile)
            await self._db.commit()
            await self._db.refresh(profile)

        return UserProfileRead.model_validate(profile)

    async def update(self, user_id: uuid.UUID, data: UserProfileUpdate) -> UserProfileRead:
        result = await self._db.execute(select(UserProfile).where(UserProfile.user_id == user_id))
        profile = result.scalar_one_or_none()
        if not profile:
            profile = UserProfile(user_id=user_id)
            self._db.add(profile)

        patch = data.model_dump(exclude_unset=True)
        for field, value in patch.items():
            if field == "education" and value is not None:
                setattr(profile, field, [e.model_dump() for e in value])
            elif field == "prep_context":
                profile.prep_context = data.prep_context.model_dump() if data.prep_context else {}
            else:
                setattr(profile, field, value)

        await self._db.commit()
        await self._db.refresh(profile)
        return UserProfileRead.model_validate(profile)

    async def extract_from_pdf(self, user: User, pdf_bytes: bytes) -> UserProfileRead:
        """
        Step 1: Parse PDF text with PyMuPDF.
        Step 2: Send to Claude for structured extraction.
        Step 3: Hydrate UserProfile.

        Silent by design — the frontend never shows an 'AI analyzing' state.
        """
        resume_text = _parse_pdf(pdf_bytes)
        charge = await charge_ai_feature(self._db, user, "profile_extract")
        async with refund_on_error(self._db, charge):
            extracted = await _extract_with_claude(resume_text, self._db)

        # Upsert profile
        result = await self._db.execute(select(UserProfile).where(UserProfile.user_id == user.id))
        profile = result.scalar_one_or_none() or UserProfile(user_id=user.id)

        profile.full_name = extracted.get("full_name")
        profile.current_role = extracted.get("current_role")
        profile.years_experience = extracted.get("years_experience")
        profile.career_track = extracted.get("career_track", "undetected")
        profile.target_roles = extracted.get("target_roles", [])
        profile.education = extracted.get("education", [])
        profile.skills = extracted.get("skills", [])
        profile.background_summary = extracted.get("background_summary")
        profile.extracted_experiences = extracted.get("extracted_experiences", [])
        profile.inferred_strengths = extracted.get("inferred_strengths", [])
        profile.inferred_gaps = extracted.get("inferred_gaps", [])

        self._db.add(profile)
        await self._db.commit()
        await self._db.refresh(profile)

        logger.info(
            "Profile extracted for user_id=%s career_track=%s", user.id, profile.career_track
        )
        return UserProfileRead.model_validate(profile)


def _parse_pdf(pdf_bytes: bytes) -> str:
    """Extract raw text from PDF using PyMuPDF. Returns concatenated page text."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    pages = [page.get_text() for page in doc]
    doc.close()
    return "\n".join(pages).strip()


async def _extract_with_claude(resume_text: str, db: AsyncSession) -> dict:
    """Call Claude claude-sonnet-4-6 for structured JSON extraction."""
    client = anthropic_client()

    message = await client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=2048,
        messages=[
            {
                "role": "user",
                "content": _EXTRACTION_PROMPT + resume_text,
            }
        ],
    )
    await track_anthropic_usage(db, message)

    first_block = message.content[0]
    raw = first_block.text.strip() if hasattr(first_block, "text") else ""  # type: ignore[union-attr]

    # Strip markdown code fences if Claude wrapped the JSON
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]

    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        logger.error("Claude returned non-JSON for profile extraction: %s", raw[:200])
        return {}
