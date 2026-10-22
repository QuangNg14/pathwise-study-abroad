"""GET /billing/costs: one public source listing every credit-charging AI feature."""

from app.api.billing import CREDIT_COST_LABELS
from app.models.credit_transaction import CREDIT_COSTS
from app.services.ai_gate import AI_FEATURE_COSTS


async def test_costs_list_every_ai_feature_with_its_charge(client) -> None:
    resp = await client.get("/billing/costs")
    assert resp.status_code == 200
    rows = {r["feature"]: r for r in resp.json()}

    expected = {a.value: c for a, c in CREDIT_COSTS.items()} | AI_FEATURE_COSTS
    assert {f: r["credits"] for f, r in rows.items()} == expected
    assert all(r["label"] and r["description"] for r in rows.values())


def test_every_charged_feature_has_a_label() -> None:
    charged = {a.value for a in CREDIT_COSTS} | set(AI_FEATURE_COSTS)
    assert charged <= set(CREDIT_COST_LABELS)
