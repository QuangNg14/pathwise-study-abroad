"""Clerk JWT claim validation: issuer and authorized party (azp)."""

import time

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException

from app.auth import clerk
from app.config import Settings, get_settings

ISSUER = "https://example.clerk.accounts.dev"
JWKS_URL = f"{ISSUER}/.well-known/jwks.json"
ORIGIN = "https://app.example.com"
KID = "test-key"

_private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_PRIVATE_PEM = _private_key.private_bytes(
    serialization.Encoding.PEM,
    serialization.PrivateFormat.PKCS8,
    serialization.NoEncryption(),
).decode()
_PUBLIC_JWK = jwt.algorithms.RSAAlgorithm.to_jwk(_private_key.public_key(), as_dict=True)
_JWKS = {"keys": [{**_PUBLIC_JWK, "alg": "RS256", "kid": KID, "use": "sig"}]}


def _token(**overrides) -> str:
    now = int(time.time())
    claims = {"sub": "user_123", "iss": ISSUER, "azp": ORIGIN, "iat": now, "exp": now + 300}
    claims.update(overrides)
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, _PRIVATE_PEM, algorithm="RS256", headers={"kid": KID})


@pytest.fixture
def clerk_settings(monkeypatch):
    def _apply(**update) -> None:
        base = {
            "clerk_jwks_url": JWKS_URL,
            "clerk_issuer": "",
            "clerk_authorized_parties": [ORIGIN],
        }
        base.update(update)
        monkeypatch.setattr(clerk, "settings", get_settings().model_copy(update=base))

    async def _fake_jwks() -> dict:
        return _JWKS

    monkeypatch.setattr(clerk, "_fetch_jwks", _fake_jwks)
    _apply()
    return _apply


async def test_valid_token_accepted(clerk_settings) -> None:
    payload = await clerk._verify_token(_token())
    assert payload["sub"] == "user_123"


async def test_token_without_azp_accepted(clerk_settings) -> None:
    payload = await clerk._verify_token(_token(azp=None))
    assert payload["sub"] == "user_123"


@pytest.mark.parametrize(
    "overrides",
    [
        {"iss": "https://evil.clerk.accounts.dev"},
        {"iss": None},
        {"azp": "https://evil.example.com"},
    ],
    ids=["wrong-iss", "missing-iss", "foreign-azp"],
)
async def test_bad_claims_rejected(clerk_settings, overrides) -> None:
    with pytest.raises(HTTPException) as exc:
        await clerk._verify_token(_token(**overrides))
    assert exc.value.status_code == 401


async def test_explicit_issuer_overrides_jwks_derivation(clerk_settings) -> None:
    clerk_settings(clerk_issuer="https://clerk.example.com")
    with pytest.raises(HTTPException):
        await clerk._verify_token(_token())
    assert await clerk._verify_token(_token(iss="https://clerk.example.com"))


async def test_azp_falls_back_to_allowed_origins(clerk_settings) -> None:
    clerk_settings(clerk_authorized_parties=[], allowed_origins=[f"{ORIGIN}/"])
    assert await clerk._verify_token(_token())
    with pytest.raises(HTTPException):
        await clerk._verify_token(_token(azp="http://localhost:9999"))


async def test_underivable_issuer_fails_closed(clerk_settings) -> None:
    clerk_settings(clerk_jwks_url="https://api.clerk.com/v1/jwks")
    with pytest.raises(HTTPException) as exc:
        await clerk._verify_token(_token())
    assert exc.value.status_code == 401


def test_issuer_and_parties_settings_from_env(monkeypatch) -> None:
    monkeypatch.setenv("CLERK_JWKS_URL", JWKS_URL)
    monkeypatch.setenv("CLERK_AUTHORIZED_PARTIES", f"{ORIGIN}, http://localhost:3000")
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.clerk_expected_issuer == ISSUER
    assert settings.clerk_expected_authorized_parties == {ORIGIN, "http://localhost:3000"}

    monkeypatch.setenv("CLERK_AUTHORIZED_PARTIES", "")
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.clerk_expected_authorized_parties == {
        o.rstrip("/") for o in settings.allowed_origins
    }
