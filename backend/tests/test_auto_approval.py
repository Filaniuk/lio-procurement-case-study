from tests.test_smoke import _auth, _signin, client


def _org_admin(slug: str, limit: float | None = 2000) -> str:
    token = client.post(
        "/auth/signup", json={"email": f"admin@{slug}.example", "password": "secret123"}
    ).json()["access_token"]
    client.post("/organizations", json={"name": slug, "slug": slug}, headers=_auth(token))
    if limit is not None:
        client.patch(
            "/organizations/me/settings", json={"auto_approval_limit": limit}, headers=_auth(token)
        )
    return token


def _request(total: float, line_total: float | None = None) -> dict:
    line_total = total if line_total is None else line_total
    return {
        "requestorName": "Rene Requester",
        "titleShortDescription": "Monitors",
        "vendorName": "Hudson Systems Inc.",
        "commodityGroupId": 15,
        "totalCost": total,
        "orderLines": [
            {"positionDescription": "24-inch monitor", "unitPrice": line_total, "amount": 1, "unit": "piece", "totalPrice": line_total}
        ],
    }


def _update(total: float) -> dict:
    update = dict(_request(total), title="Monitors")
    del update["titleShortDescription"]
    return update


def _actions(token: str, request_id: str) -> list[str]:
    activity = client.get(f"/requests/{request_id}/activity", headers=_auth(token)).json()
    return [a["action"] for a in activity]


def test_a_request_under_the_limit_is_approved_automatically():
    token = _org_admin("auto-under")

    r = client.post("/requests", json=_request(1999.99), headers=_auth(token)).json()

    assert r["approval_status"] == "approved"
    assert r["approved_by"] is None
    assert r["approved_at"] is not None
    assert "auto_approved" in _actions(token, r["id"])


def test_a_request_at_the_limit_needs_approval():
    token = _org_admin("auto-at")

    r = client.post("/requests", json=_request(2000), headers=_auth(token)).json()

    assert r["approval_status"] == "pending"


def test_an_organization_without_a_limit_approves_nothing_automatically():
    token = _org_admin("auto-none", limit=None)

    r = client.post("/requests", json=_request(10), headers=_auth(token)).json()

    assert r["approval_status"] == "pending"


def test_raising_the_total_of_an_automatic_approval_needs_approval_again():
    token = _org_admin("auto-raise")
    request_id = client.post("/requests", json=_request(100), headers=_auth(token)).json()["id"]

    r = client.put(f"/requests/{request_id}", json=_update(50000), headers=_auth(token)).json()

    assert r["approval_status"] == "pending"
    assert r["approved_at"] is None
    assert "approval_required" in _actions(token, request_id)


def test_lowering_a_pending_total_under_the_limit_approves_it():
    token = _org_admin("auto-lower")
    request_id = client.post("/requests", json=_request(5000), headers=_auth(token)).json()["id"]

    r = client.put(f"/requests/{request_id}", json=_update(500), headers=_auth(token)).json()

    assert r["approval_status"] == "approved"


def test_a_decision_by_a_person_is_kept_when_the_total_changes():
    token = _org_admin("auto-person")
    request_id = client.post("/requests", json=_request(5000), headers=_auth(token)).json()["id"]
    client.patch(f"/requests/{request_id}/approval", json={"decision": "rejected"}, headers=_auth(token))

    r = client.put(f"/requests/{request_id}", json=_update(500), headers=_auth(token)).json()

    assert r["approval_status"] == "rejected"


def test_raising_the_total_of_an_approval_by_a_person_needs_approval_again():
    token = _org_admin("auto-person-raised")
    request_id = client.post("/requests", json=_request(5000), headers=_auth(token)).json()["id"]
    client.patch(f"/requests/{request_id}/approval", json={"decision": "approved"}, headers=_auth(token))

    r = client.put(f"/requests/{request_id}", json=_update(9000), headers=_auth(token)).json()

    assert r["approval_status"] == "pending"
    assert r["approved_by"] is None
    assert r["approved_at"] is None
    assert "approval_required" in _actions(token, request_id)


def test_lowering_the_total_of_an_approval_by_a_person_keeps_it():
    token = _org_admin("auto-person-lowered")
    request_id = client.post("/requests", json=_request(5000), headers=_auth(token)).json()["id"]
    client.patch(f"/requests/{request_id}/approval", json={"decision": "approved"}, headers=_auth(token))

    r = client.put(f"/requests/{request_id}", json=_update(4000), headers=_auth(token)).json()

    assert r["approval_status"] == "approved"
    assert r["approved_by"] is not None


def test_raising_the_total_of_a_rejection_keeps_it_rejected():
    token = _org_admin("auto-person-rejected")
    request_id = client.post("/requests", json=_request(5000), headers=_auth(token)).json()["id"]
    client.patch(f"/requests/{request_id}/approval", json={"decision": "rejected"}, headers=_auth(token))

    r = client.put(f"/requests/{request_id}", json=_update(9000), headers=_auth(token)).json()

    assert r["approval_status"] == "rejected"


def test_order_lines_over_the_limit_need_approval_even_with_a_lower_total():
    token = _org_admin("auto-lines")

    r = client.post("/requests", json=_request(10, line_total=50000), headers=_auth(token)).json()

    assert r["approval_status"] == "pending"


def test_acme_approves_requests_under_2000_automatically():
    token = _signin("admin@acme.com")

    settings = client.get("/organizations/me/settings", headers=_auth(token)).json()

    assert settings["auto_approval_limit"] == 2000


def test_clearing_the_limit_turns_automatic_approval_off():
    token = _org_admin("auto-cleared")
    client.patch("/organizations/me/settings", json={"auto_approval_limit": None}, headers=_auth(token))

    r = client.post("/requests", json=_request(10), headers=_auth(token)).json()

    assert r["approval_status"] == "pending"


def test_the_limit_must_be_positive():
    token = _org_admin("auto-negative", limit=None)

    r = client.patch(
        "/organizations/me/settings", json={"auto_approval_limit": -1}, headers=_auth(token)
    )

    assert r.status_code == 422
