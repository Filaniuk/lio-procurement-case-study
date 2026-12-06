import json
from types import SimpleNamespace

import httpx
import openai
import pytest
from sqlalchemy import select

from app.core.config import settings
from app.schemas.organizations import CommodityRule
from app.services import commodity_rules
from app.services.commodity_rules import rule_commodity_group

from tests.test_smoke import _auth, _signin, client

RULES = [
    CommodityRule(items="cable ties", synonyms=["cable tie", "zip tie"], commodity_group_id=11),
    CommodityRule(items="printer toner", synonyms=["toner"], commodity_group_id=29),
    CommodityRule(
        items="software subscriptions",
        synonyms=["software subscription", "saas"],
        commodity_group_id=2001,
        max_unit_price=2000,
    ),
]

CABLE_TIE_RANGES = [
    CommodityRule(items="cable ties", synonyms=["cable tie"], commodity_group_id=11, min_unit_price=20, max_unit_price=100),
    CommodityRule(items="cable ties", synonyms=["cable tie"], commodity_group_id=15, min_unit_price=100, max_unit_price=500),
]


class FakeOpenAI:
    def __init__(self, answer: dict | Exception):
        self.answer = answer
        self.prompts: list[str] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def __call__(self, **_options) -> "FakeOpenAI":
        return self

    def _create(self, messages: list[dict], **_options) -> SimpleNamespace:
        self.prompts.append(messages[-1]["content"])
        if isinstance(self.answer, Exception):
            raise self.answer
        message = SimpleNamespace(role="assistant", content=json.dumps(self.answer))
        return SimpleNamespace(choices=[SimpleNamespace(index=0, message=message, finish_reason="stop")])


@pytest.fixture
def fake_ai(monkeypatch):
    def install(answer: dict | Exception) -> FakeOpenAI:
        fake = FakeOpenAI(answer)
        monkeypatch.setattr(commodity_rules, "OpenAI", fake)
        monkeypatch.setattr(settings, "openai_api_key", "test-key")
        return fake

    return install


def test_the_rule_chosen_by_the_ai_sets_the_group(fake_ai):
    fake_ai({"rule": 2})

    assert rule_commodity_group(RULES, "Printing supplies", [("HP 26A black cartridge", 89)]) == 29


def test_no_group_when_the_ai_finds_no_matching_rule(fake_ai):
    fake_ai({"rule": None})

    assert rule_commodity_group(RULES, "Laptops", [("Business laptop 14 in", 1500)]) is None


def test_synonyms_decide_when_the_ai_times_out(fake_ai):
    fake_ai(openai.APITimeoutError(request=httpx.Request("POST", "https://api.openai.example/v1")))

    assert rule_commodity_group(RULES, "Fasteners", [("Nylon zip ties, pack of 100", 13)]) == 11


def test_synonyms_decide_when_the_ai_answers_an_unknown_rule(fake_ai):
    fake_ai({"rule": 7})

    assert rule_commodity_group(RULES, "Toner", [("Toner cartridge black", 89)]) == 29


def test_synonyms_decide_without_an_api_key():
    assert rule_commodity_group(RULES, "Toner", [("Toner cartridge black", 89)]) == 29


def test_a_rule_above_its_max_unit_price_is_not_offered_to_the_ai(fake_ai):
    fake = fake_ai({"rule": None})

    rule_commodity_group(RULES, "Software", [("Project tool, annual software subscription", 5000)])

    assert "software subscriptions" not in fake.prompts[0]


def test_a_rule_above_its_max_unit_price_is_not_matched_by_synonyms():
    assert rule_commodity_group(RULES, "Software", [("Annual software subscription", 5000)]) is None


def test_the_unit_price_range_picks_the_group():
    assert rule_commodity_group(CABLE_TIE_RANGES, "Fasteners", [("Nylon cable ties", 60)]) == 11
    assert rule_commodity_group(CABLE_TIE_RANGES, "Fasteners", [("Premium cable ties", 300)]) == 15


def test_a_unit_price_on_the_boundary_belongs_to_the_lower_range():
    assert rule_commodity_group(CABLE_TIE_RANGES, "Fasteners", [("Cable ties", 100)]) == 11


def test_no_group_outside_every_unit_price_range():
    assert rule_commodity_group(CABLE_TIE_RANGES, "Fasteners", [("Cable ties", 20)]) is None
    assert rule_commodity_group(CABLE_TIE_RANGES, "Fasteners", [("Cable ties", 501)]) is None


def test_any_order_line_can_fit_the_unit_price_range():
    lines = [("Cable ties", 5), ("Premium cable ties", 300)]

    assert rule_commodity_group(CABLE_TIE_RANGES, "Fasteners", lines) == 15


def test_a_rule_without_a_range_applies_without_order_lines():
    assert rule_commodity_group(RULES, "Toner cartridge black", []) == 29


def test_no_ai_call_without_rules(fake_ai):
    fake = fake_ai({"rule": 1})

    assert rule_commodity_group([], "Toner", [("Toner cartridge", 89)]) is None
    assert fake.prompts == []


def _new_org_admin(slug: str) -> str:
    token = client.post(
        "/auth/signup", json={"email": f"admin@{slug}.example", "password": "secret123"}
    ).json()["access_token"]
    client.post("/organizations", json={"name": slug, "slug": slug}, headers=_auth(token))
    return token


CABLE_TIES = {"items": "cable ties", "synonyms": ["zip tie"], "commodity_group_id": 11}


def _request(line: str, commodity_group_id: int = 15) -> dict:
    return {
        "requestorName": "Rene Requester",
        "titleShortDescription": "Supplies",
        "vendorName": "OfficePrint LLC",
        "commodityGroupId": commodity_group_id,
        "totalCost": 356.0,
        "orderLines": [
            {"positionDescription": line, "unitPrice": 89, "amount": 4, "unit": "pieces", "totalPrice": 356}
        ],
    }


def _org_with_rules(slug: str) -> str:
    token = _new_org_admin(slug)
    client.patch(
        "/organizations/me/settings",
        json={"commodity_rules": [rule.model_dump() for rule in RULES]},
        headers=_auth(token),
    )
    return token


def test_a_rule_sets_the_group_when_a_request_is_created():
    token = _org_with_rules("rules-create")

    r = client.post("/requests", json=_request("HP 26A toner cartridge"), headers=_auth(token))

    assert r.status_code == 201
    assert r.json()["commodity_group_id"] == 29
    activity = client.get(f"/requests/{r.json()['id']}/activity", headers=_auth(token)).json()
    assert "commodity_rule_applied" in [a["action"] for a in activity]


def test_a_rule_sets_the_group_when_a_request_is_updated():
    token = _org_with_rules("rules-update")
    request_id = client.post(
        "/requests", json=_request("Ergonomic chair"), headers=_auth(token)
    ).json()["id"]

    update = dict(_request("Nylon zip ties, pack of 100"), title="Supplies")
    del update["titleShortDescription"]
    r = client.put(f"/requests/{request_id}", json=update, headers=_auth(token))

    assert r.status_code == 200
    assert r.json()["commodity_group_id"] == 11


def test_an_organization_without_rules_keeps_the_chosen_group():
    token = _new_org_admin("rules-none")

    r = client.post("/requests", json=_request("HP 26A toner cartridge"), headers=_auth(token))

    assert r.json()["commodity_group_id"] == 15


def test_extraction_returns_the_group_of_the_matching_rule(monkeypatch):
    from app.routers import extraction as extraction_router
    from app.schemas.extraction import ExtractedVendorData, ExtractionResponse, OrderLineData

    extracted = ExtractedVendorData(
        title="Printer supplies",
        vendor_name="OfficePrint LLC",
        order_lines=[OrderLineData(position_description="HP 26A toner cartridge", total_price=356)],
        total_cost=356,
        commodity_group_id=204,
        commodity_group_name="Toner Cartridges",
    )
    monkeypatch.setattr(
        extraction_router,
        "extract_vendor_data",
        lambda text, db: ExtractionResponse(success=True, data=extracted),
    )
    token = _org_with_rules("rules-extraction")

    r = client.post("/extraction", json={"text": "Quote"}, headers=_auth(token))

    assert r.json()["data"]["commodityGroupId"] == 29
    assert r.json()["data"]["commodityGroupName"] == "Hardware"


def test_acme_is_seeded_with_its_three_exceptions():
    token = _signin("admin@acme.com")

    rules = client.get("/organizations/me/settings", headers=_auth(token)).json()["commodity_rules"]

    assert [
        (r["items"], r["commodity_group_id"], r["min_unit_price"], r["max_unit_price"]) for r in rules
    ] == [
        ("cable ties", 11, None, None),
        ("printer toner", 29, None, None),
        ("software subscriptions (software paid per user or per period)", 2001, None, 2000),
    ]


def test_seeding_keeps_rules_an_admin_changed():
    from app.models import Organization
    from app.seed import seed
    from tests.test_smoke import TestingSession

    with TestingSession() as db:
        acme = db.scalar(select(Organization).where(Organization.slug == "acme"))
        original = acme.settings
        acme.settings = {**original, "commodity_rules": []}
        db.commit()
        seed(db)
        db.refresh(acme)
        kept = acme.settings["commodity_rules"]
        acme.settings = original
        db.commit()

    assert kept == []


def test_updating_one_setting_keeps_the_others():
    token = _new_org_admin("rules-merge")
    client.patch(
        "/organizations/me/settings", json={"commodity_rules": [CABLE_TIES]}, headers=_auth(token)
    )

    r = client.patch(
        "/organizations/me/settings", json={"required_fields": ["vat_id"]}, headers=_auth(token)
    )

    assert r.status_code == 200
    assert r.json()["required_fields"] == ["vat_id"]
    assert r.json()["commodity_rules"][0]["items"] == "cable ties"


def test_rule_with_an_unknown_commodity_group_is_rejected():
    token = _new_org_admin("rules-unknown-group")

    r = client.patch(
        "/organizations/me/settings",
        json={"commodity_rules": [dict(CABLE_TIES, commodity_group_id=999999)]},
        headers=_auth(token),
    )

    assert r.status_code == 422
    assert "999999" in r.json()["detail"]


def _save_rules(slug: str, rules: list[dict]):
    token = _new_org_admin(slug)
    return client.patch("/organizations/me/settings", json={"commodity_rules": rules}, headers=_auth(token))


def _cable_ties(min_unit_price: float | None, max_unit_price: float | None, items: str = "cable ties") -> dict:
    return dict(CABLE_TIES, items=items, min_unit_price=min_unit_price, max_unit_price=max_unit_price)


def test_overlapping_unit_price_ranges_for_the_same_items_are_rejected():
    r = _save_rules("rules-overlap", [_cable_ties(20, 150), _cable_ties(100, 500)])

    assert r.status_code == 422
    assert "cable ties" in r.json()["detail"]


def test_ranges_sharing_a_boundary_do_not_overlap():
    r = _save_rules("rules-adjacent", [_cable_ties(20, 100), _cable_ties(100, 500)])

    assert r.status_code == 200


def test_a_rule_without_a_range_overlaps_every_range_of_the_same_items():
    r = _save_rules("rules-open", [_cable_ties(None, None), _cable_ties(100, 500)])

    assert r.status_code == 422


def test_items_are_compared_ignoring_case_and_spaces():
    r = _save_rules("rules-case", [_cable_ties(20, 150), _cable_ties(100, 500, items=" Cable Ties ")])

    assert r.status_code == 422


def test_different_items_may_have_overlapping_ranges():
    r = _save_rules("rules-different", [_cable_ties(20, 150), _cable_ties(100, 500, items="zip ties")])

    assert r.status_code == 200


def test_a_min_unit_price_must_be_below_the_max():
    r = _save_rules("rules-inverted", [_cable_ties(500, 100)])

    assert r.status_code == 422
