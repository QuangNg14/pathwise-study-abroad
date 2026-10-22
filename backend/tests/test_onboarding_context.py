import importlib.util
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.schemas.user import PrepContext, UserProfileUpdate
from tests.conftest import make_user

VERSIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"


def test_prep_context_accepts_onboarding_answers() -> None:
    ctx = PrepContext(
        search_stage="interviewing",
        timeline="this_week",
        field="Software & Data",
        markets=["us", "vietnam"],
    )
    assert ctx.model_dump() == {
        "search_stage": "interviewing",
        "timeline": "this_week",
        "field": "Software & Data",
        "markets": ["us", "vietnam"],
    }


@pytest.mark.parametrize(
    "payload",
    [
        {"search_stage": "hacking"},
        {"timeline": "yesterday"},
        {"markets": ["mars"]},
        {"field": "x" * 41},
        {"unexpected": True},
    ],
)
def test_prep_context_rejects_unknown_values(payload: dict) -> None:
    with pytest.raises(ValidationError):
        PrepContext(**payload)


def test_profile_update_stores_complete_prep_context() -> None:
    body = UserProfileUpdate(prep_context={"search_stage": "offer", "markets": ["remote"]})
    assert body.prep_context is not None
    assert body.prep_context.model_dump() == {
        "search_stage": "offer",
        "timeline": None,
        "field": None,
        "markets": ["remote"],
    }


def test_migration_022_adds_prep_context_after_021() -> None:
    path = VERSIONS / "022_profile_prep_context.py"
    spec = importlib.util.spec_from_file_location("m022", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.revision == "022"
    assert module.down_revision == "021"
    assert "ADD COLUMN IF NOT EXISTS prep_context JSONB" in path.read_text(encoding="utf-8")


async def test_balance_includes_tier(client, override_user) -> None:
    from app.models.user import UserTier

    override_user(make_user(tier=UserTier.pro))
    resp = await client.get("/billing/balance")
    assert resp.status_code == 200
    assert resp.json() == {"credits_remaining": 10, "tier": "pro", "card_portal": False}
