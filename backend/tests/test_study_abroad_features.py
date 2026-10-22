"""Study-abroad pillar rollout gates (off / staff / on)."""

import pytest

from app.config import get_settings
from app.models.user_role import UserRole

from .conftest import make_user


@pytest.fixture
def pillar_state(monkeypatch):
    def _set(state: str) -> None:
        monkeypatch.setattr(get_settings(), "feature_research", state)

    return _set


def _mentor():
    user = make_user()
    user.roles = [UserRole(role="pathwise_mentor", scope="")]
    return user


async def test_features_report_off_for_anonymous(client, pillar_state) -> None:
    pillar_state("staff")
    resp = await client.get("/journey/features")
    assert resp.status_code == 200
    assert resp.json()["pillars"]["research"] is False


@pytest.mark.parametrize(
    ("state", "who", "expected"),
    [
        ("off", "user", False),
        ("off", "mentor", False),
        ("staff", "user", False),
        ("staff", "mentor", True),
        ("staff", "admin", True),
        ("on", "user", True),
    ],
)
async def test_features_follow_state_and_role(
    client, override_user, pillar_state, state, who, expected
) -> None:
    from app.auth.clerk import get_current_user_optional
    from app.main import app

    pillar_state(state)
    user = {"user": make_user(), "mentor": _mentor(), "admin": make_user(is_admin=True)}[who]
    override_user(user)
    app.dependency_overrides[get_current_user_optional] = lambda: user
    resp = await client.get("/journey/features")
    assert resp.json()["pillars"]["research"] is expected


async def test_gated_router_hides_pillar_when_off(client, override_user, pillar_state) -> None:
    from fastapi import APIRouter, Depends, FastAPI
    from httpx import ASGITransport, AsyncClient

    from app.auth.clerk import get_current_user
    from app.services.features import require_pillar

    router = APIRouter(dependencies=[Depends(require_pillar("research"))])

    @router.get("/probe")
    async def probe() -> dict:
        return {"ok": True}

    probe_app = FastAPI()
    probe_app.include_router(router)
    probe_app.dependency_overrides[get_current_user] = lambda: make_user()
    async with AsyncClient(transport=ASGITransport(app=probe_app), base_url="http://t") as ac:
        pillar_state("off")
        assert (await ac.get("/probe")).status_code == 404
        pillar_state("on")
        assert (await ac.get("/probe")).status_code == 200
