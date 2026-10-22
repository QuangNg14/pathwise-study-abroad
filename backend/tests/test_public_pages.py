"""The account-deletion instructions page must be reachable signed out (store web-link rule)."""

import re
from pathlib import Path

import pytest

FRONTEND = Path(__file__).resolve().parent.parent.parent / "frontend" / "src"
ROUTE_ACCESS = FRONTEND / "lib" / "route-access.ts"

pytestmark = pytest.mark.skipif(not ROUTE_ACCESS.exists(), reason="frontend not checked out")


def _prefixes(name: str) -> list[str]:
    source = ROUTE_ACCESS.read_text(encoding="utf-8")
    block = re.search(rf"{name} = \[(.*?)\]", source, re.S)
    assert block, f"{name} not found in route-access.ts"
    return re.findall(r'"([^"]+)"', block.group(1))


def _is_protected(path: str) -> bool:
    return any(path == p or path.startswith(f"{p}/") for p in _prefixes("PROTECTED_PREFIXES"))


def test_account_delete_page_is_public() -> None:
    assert "/account/delete" in _prefixes("PUBLIC_PREFIXES")
    assert not _is_protected("/account/delete")
    assert (FRONTEND / "app" / "account" / "delete" / "page.tsx").exists()


def test_settings_page_stays_private() -> None:
    assert _is_protected("/settings")
    assert not any(r.startswith("/settings") for r in _prefixes("PUBLIC_PREFIXES"))
