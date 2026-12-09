"""Transfer a requisition to another filler with Task/$transfer (AU eRequesting, ft_fulfilment-transfer)."""
import os

import pytest

os.environ["TESTING"] = "true"

BASE = "https://fhir.test/fhir"
HEADERS = {"X-FHIR-Server-URL": BASE}
SCT = "http://snomed.info/sct"
HPIO = "http://ns.electronichealth.net.au/id/hi/hpio/1.0"
OWN = "http://myclinic.example.org.au/identifier"
OTHER = "http://ns.electronichealth.net.au/id/hpio-scoped/order/1.0/8003629900040359"
GROUP_TAG = {"system": "http://terminology.hl7.org.au/CodeSystem/resource-tag", "code": "fulfilment-task-group"}
RESULT_SYSTEM = "http://hl7.org.au/fhir/ereq/CodeSystem/au-erequesting-request-operation-result"
PATHOLOGY, IMAGING = "108252007", "363679005"


# ── builders ────────────────────────────────────────────────────────────────

def group_identifier(value="26-334580", system=OWN):
    return {"use": "usual", "system": system, "value": value,
            "type": {"coding": [{"system": "http://terminology.hl7.org/CodeSystem/v2-0203", "code": "PGN"}]}}


def group_task(task_id="g1", value="26-334580", system=OWN, authored="2026-08-25T14:13:23+10:00",
               updated="2026-08-25T04:13:23Z", owner="Organization/bathurst-pathology", status="requested"):
    task = {"resourceType": "Task", "id": task_id, "status": status, "intent": "order",
            "meta": {"tag": [GROUP_TAG], "lastUpdated": updated},
            "groupIdentifier": group_identifier(value, system), "authoredOn": authored,
            "for": {"reference": "Patient/p1"}}
    if owner:
        task["owner"] = {"reference": owner}
    return task


def child(task_id, sr_id, status="requested", business=None, parent="g1"):
    task = {"resourceType": "Task", "id": task_id, "status": status, "intent": "order",
            "partOf": [{"reference": f"Task/{parent}"}], "focus": {"reference": f"ServiceRequest/{sr_id}"}}
    if business:
        task["businessStatus"] = {"coding": [{"code": business}]}
    return task


def sr(sr_id, category=PATHOLOGY, status="active", text="FBC"):
    return {"resourceType": "ServiceRequest", "id": sr_id, "status": status, "code": {"text": text},
            "category": [{"coding": [{"system": SCT, "code": category}]}]}


def org(org_id, name, code):
    return {"resourceType": "Organization", "id": org_id, "name": name,
            "identifier": [{"system": HPIO, "value": "8003620000000001"}],
            "type": [{"coding": [{"system": SCT, "code": code}]}]}


def bundle(*resources):
    return {"resourceType": "Bundle", "type": "searchset", "total": len(resources),
            "entry": [{"resource": r} for r in resources]}


PATIENT = {"resourceType": "Patient", "id": "p1", "birthDate": "1970-01-01",
           "name": [{"given": ["Terence"], "family": "Baldry"}]}
BATHURST = org("bathurst-pathology", "Bathurst Pathology", "310074003")
KUNUNURRA = org("kununurra-pathology", "Kununurra Pathology", "310074003")
SUNSHINE_RAD = org("sunshine-radiology", "Sunshine Radiology", "708175003")


@pytest.fixture
def client():
    from app import app
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c


def mock_requisition(requests_mock, groups, children=(), service_requests=(), includes=(PATIENT, BATHURST)):
    """Group search (by group-identifier) and child search (by part-of) on the mocked server."""
    def tasks(request, context):
        if "part-of" in request.qs:
            return bundle(*children, *service_requests)
        return bundle(*groups, *includes)
    requests_mock.get(f"{BASE}/Task", json=tasks)


# ── pure logic ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("categories,expected", [
    ([PATHOLOGY, PATHOLOGY], "pathology"),
    ([IMAGING], "radiology"),
    ([PATHOLOGY, IMAGING], "mixed"),
    (["999999"], "unknown"),
    ([], "unknown"),
])
def test_request_kind_comes_from_service_request_category(categories, expected):
    from transfer import request_kind
    assert request_kind([sr(f"s{i}", c) for i, c in enumerate(categories)]) == expected


@pytest.mark.parametrize("code,expected", [
    ("310074003", "pathology"), ("309950003", "pathology"),
    ("708175003", "radiology"), ("284546000", "radiology"),
    ("22232009", None),  # hospital
])
def test_org_kind_uses_snomed_type_only(code, expected):
    from transfer import org_kind
    assert org_kind(org("o", "Somewhere", code)) == expected


def test_org_kind_ignores_name_hints():
    from transfer import org_kind
    assert org_kind({"resourceType": "Organization", "name": "Pathology Lab Without Type"}) is None


def test_current_fulfilment_is_newest_by_authored_on_across_timezones():
    from transfer import current_fulfilment
    older = group_task("old", authored="2026-08-25T14:00:00+10:00")
    newer = group_task("new", authored="2026-08-25T05:00:00+00:00")  # 15:00 in +10:00
    current, ambiguous = current_fulfilment([newer, older][::-1])
    assert current["id"] == "new" and not ambiguous


def test_current_fulfilment_tie_breaks_on_last_updated_and_flags_ambiguity():
    from transfer import current_fulfilment
    a = group_task("a", authored="2026-08-25T09:45:00+10:00", updated="2026-08-25T00:00:00Z")
    b = group_task("b", authored="2026-08-25T09:45:00+10:00", updated="2026-08-26T00:00:00Z")
    current, ambiguous = current_fulfilment([a, b])
    assert current["id"] == "b" and ambiguous


@pytest.mark.parametrize("children,srs,expected", [
    ([child("c1", "s1")], [sr("s1")], None),
    ([child("c1", "s1", "in-progress")], [sr("s1")], "fulfilment-active-elsewhere"),
    ([child("c1", "s1", "on-hold")], [sr("s1")], "fulfilment-active-elsewhere"),
    ([child("c1", "s1", "completed")], [sr("s1")], "fulfilment-completed"),
    ([child("c1", "s1", "completed"), child("c2", "s2", "in-progress")], [sr("s1"), sr("s2")],
     "fulfilment-active-elsewhere"),  # active is reported before completed
    ([child("c1", "s1", "cancelled")], [sr("s1", status="revoked")], "request-cancelled-placer"),
    ([child("c1", "s1", "rejected", "request-data-issue")], [sr("s1")], "request-data-issue"),
    ([child("c1", "s1", "cancelled")], [sr("s1")], "request-data-issue"),
    ([child("c1", "s1", "rejected", "service-not-available")], [sr("s1")], None),
    ([child("c1", "s1", "failed")], [sr("s1")], None),
])
def test_predicted_refusal_follows_the_servers_evaluation_order(children, srs, expected):
    from transfer import predicted_refusal
    assert predicted_refusal(srs, children) == expected


def test_transfer_parameters_carry_full_identifier_and_literal_org_reference():
    from transfer import transfer_parameters
    gid = group_identifier()
    params = transfer_parameters(gid, "kununurra-pathology", "Kununurra Pathology")
    assert params == {"resourceType": "Parameters", "parameter": [
        {"name": "requisition", "valueIdentifier": gid},
        {"name": "organization", "valueReference": {"reference": "Organization/kununurra-pathology",
                                                    "display": "Kununurra Pathology"}},
    ]}


@pytest.mark.parametrize("code,severity,has_task", [
    ("ok", "success", True), ("already-fulfiller", "warning", True),
    ("fulfilment-active-elsewhere", "warning", False), ("request-data-issue", "danger", False),
])
def test_interpret_result(code, severity, has_task):
    from transfer import interpret_result
    params = {"resourceType": "Parameters", "parameter": [
        {"name": "result", "valueCoding": {"system": RESULT_SYSTEM, "code": code}}]}
    if has_task:
        params["parameter"].append({"name": "groupTask", "valueReference": {"reference": "Task/new1"}})
    result = interpret_result(params)
    assert result["code"] == code and result["severity"] == severity and result["message"]
    assert result["group_task"] == ("Task/new1" if has_task else None)


# ── GET /api/transfer/requisitions ─────────────────────────────────────────

def test_requisitions_lists_distinct_own_values(client, requests_mock):
    requests_mock.get(f"{BASE}/Task", json=bundle(
        group_task("a", "26-334580"), group_task("b", "26-334580"), group_task("c", "26-427940")))

    values = client.get("/api/transfer/requisitions", headers=HEADERS).get_json()

    assert values == ["26-334580", "26-427940"]
    assert requests_mock.last_request.qs["group-identifier"] == [f"{OWN}|".lower()]


# ── GET /api/transfer/lookup ───────────────────────────────────────────────

def test_lookup_not_found(client, requests_mock):
    mock_requisition(requests_mock, groups=[], includes=[])
    resp = client.get("/api/transfer/lookup?requisition=nope", headers=HEADERS)
    assert resp.status_code == 404 and resp.get_json()["status"] == "not-found"


def test_lookup_asks_to_choose_when_several_systems_match(client, requests_mock):
    mock_requisition(requests_mock, groups=[group_task("a", "X1", OWN), group_task("b", "X1", OTHER)])

    data = client.get("/api/transfer/lookup?requisition=X1", headers=HEADERS).get_json()

    assert data["status"] == "choose-system"
    assert {s["system"] for s in data["systems"]} == {OWN, OTHER}
    assert next(s for s in data["systems"] if s["system"] == OTHER)["label"].endswith("8003629900040359")


def test_lookup_summary(client, requests_mock):
    old = group_task("g0", authored="2026-08-01T00:00:00+10:00", status="cancelled")
    current = group_task("g1")
    mock_requisition(requests_mock, groups=[old, current],
                     children=[child("c1", "s1"), child("c2", "s2")],
                     service_requests=[sr("s1", text="FBC"), sr("s2", text="LFT")])

    data = client.get("/api/transfer/lookup?requisition=26-334580", headers=HEADERS).get_json()

    assert data["status"] == "found"
    assert data["kind"] == "pathology" and data["own"] is True
    assert data["requisition"] == group_identifier()
    assert data["group_task"]["id"] == "g1" and data["previous_sets"] == 1
    assert data["owner"] == {"reference": "Organization/bathurst-pathology", "id": "bathurst-pathology",
                             "display": "Bathurst Pathology"}
    assert data["patient"]["name"] == "Terence Baldry"
    assert [t["display"] for t in data["tests"]] == ["FBC", "LFT"]
    assert data["warning"] is None
    child_search = next(r for r in requests_mock.request_history if "part-of" in r.qs)
    assert child_search.qs["part-of"] == ["task/g1"]


def test_lookup_with_system_filters_to_that_system(client, requests_mock):
    mock_requisition(requests_mock, groups=[group_task("a", "X1", OWN), group_task("b", "X1", OTHER)],
                     children=[child("c1", "s1", parent="b")], service_requests=[sr("s1")])

    data = client.get(f"/api/transfer/lookup?requisition=X1&system={OTHER}", headers=HEADERS).get_json()

    assert data["status"] == "found" and data["group_task"]["id"] == "b" and data["own"] is False


def test_lookup_unassigned_and_warning(client, requests_mock):
    mock_requisition(requests_mock, groups=[group_task(owner=None)],
                     children=[child("c1", "s1", "in-progress")], service_requests=[sr("s1")], includes=[PATIENT])

    data = client.get("/api/transfer/lookup?requisition=26-334580", headers=HEADERS).get_json()

    assert data["owner"] is None
    assert data["warning"]["code"] == "fulfilment-active-elsewhere"


# ── GET /api/transfer/targets ──────────────────────────────────────────────

def test_targets_are_filtered_by_snomed_type_for_the_kind(client, requests_mock):
    requests_mock.get(f"{BASE}/Organization", json=bundle(KUNUNURRA, BATHURST))

    orgs = client.get("/api/transfer/targets?kind=pathology", headers=HEADERS).get_json()

    assert [o["id"] for o in orgs] == ["bathurst-pathology", "kununurra-pathology"]
    assert requests_mock.last_request.qs["type"] == [f"{SCT}|310074003,{SCT}|309950003".lower()]


def test_targets_drop_orgs_the_server_returned_with_another_kind(client, requests_mock):
    requests_mock.get(f"{BASE}/Organization", json=bundle(KUNUNURRA, SUNSHINE_RAD))
    orgs = client.get("/api/transfer/targets?kind=pathology", headers=HEADERS).get_json()
    assert [o["id"] for o in orgs] == ["kununurra-pathology"]


def test_targets_reject_unknown_kind(client):
    assert client.get("/api/transfer/targets?kind=mixed", headers=HEADERS).status_code == 400


# ── POST /api/transfer ─────────────────────────────────────────────────────

def _post(client, **body):
    payload = {"requisition": "26-334580", "system": OWN, "organization": "kununurra-pathology"}
    payload.update(body)
    return client.post("/api/transfer", json=payload, headers=HEADERS)


def test_transfer_posts_parameters_and_returns_exchange(client, requests_mock):
    mock_requisition(requests_mock, groups=[group_task()], children=[child("c1", "s1")], service_requests=[sr("s1")])
    requests_mock.get(f"{BASE}/Organization/kununurra-pathology", json=KUNUNURRA)
    response = {"resourceType": "Parameters", "parameter": [
        {"name": "groupTask", "valueReference": {"reference": "Task/new1"}},
        {"name": "result", "valueCoding": {"system": RESULT_SYSTEM, "code": "ok", "display": "OK"}}]}
    op = requests_mock.post(f"{BASE}/Task/$transfer", json=response)

    data = _post(client).get_json()

    sent = op.last_request.json()
    assert sent["parameter"][0] == {"name": "requisition", "valueIdentifier": group_identifier()}
    assert sent["parameter"][1]["valueReference"]["reference"] == "Organization/kununurra-pathology"
    assert op.last_request.headers["Content-Type"] == "application/fhir+json"
    assert data["result"]["code"] == "ok" and data["result"]["group_task"] == "Task/new1"
    assert data["exchange"]["request"]["body"] == sent
    assert data["exchange"]["response"] == {"status": 200, "body": response}
    assert data["target"] == {"id": "kununurra-pathology", "name": "Kununurra Pathology", "hpio": "8003620000000001"}
    assert data["kind"] == "pathology"


def test_transfer_refuses_kind_mismatch_without_calling_the_operation(client, requests_mock):
    mock_requisition(requests_mock, groups=[group_task()], children=[child("c1", "s1")], service_requests=[sr("s1")])
    requests_mock.get(f"{BASE}/Organization/sunshine-radiology", json=SUNSHINE_RAD)
    op = requests_mock.post(f"{BASE}/Task/$transfer", json={})

    resp = _post(client, organization="sunshine-radiology")

    assert resp.status_code == 422 and resp.get_json()["refused"] == "kind-mismatch"
    assert not op.called


def test_transfer_refuses_mixed_kind(client, requests_mock):
    mock_requisition(requests_mock, groups=[group_task()], children=[child("c1", "s1"), child("c2", "s2")],
                     service_requests=[sr("s1"), sr("s2", IMAGING)])
    requests_mock.get(f"{BASE}/Organization/kununurra-pathology", json=KUNUNURRA)
    op = requests_mock.post(f"{BASE}/Task/$transfer", json={})

    resp = _post(client)

    assert resp.status_code == 422 and resp.get_json()["refused"] == "kind-unclear"
    assert not op.called


def test_transfer_of_another_placers_requisition_needs_confirmation(client, requests_mock):
    mock_requisition(requests_mock, groups=[group_task(system=OTHER)], children=[child("c1", "s1")],
                     service_requests=[sr("s1")])
    requests_mock.get(f"{BASE}/Organization/kununurra-pathology", json=KUNUNURRA)
    op = requests_mock.post(f"{BASE}/Task/$transfer", json={"resourceType": "Parameters", "parameter": [
        {"name": "result", "valueCoding": {"system": RESULT_SYSTEM, "code": "ok"}}]})

    unconfirmed = _post(client, system=OTHER)
    assert unconfirmed.status_code == 409 and unconfirmed.get_json()["refused"] == "confirm-other-placer"
    assert not op.called

    confirmed = _post(client, system=OTHER, confirm_other_placer=True)
    assert confirmed.status_code == 200 and op.called


def test_transfer_passes_operation_outcome_through(client, requests_mock):
    mock_requisition(requests_mock, groups=[group_task()], children=[child("c1", "s1")], service_requests=[sr("s1")])
    requests_mock.get(f"{BASE}/Organization/kununurra-pathology", json=KUNUNURRA)
    outcome = {"resourceType": "OperationOutcome",
               "issue": [{"severity": "error", "code": "processing", "diagnostics": "Boom"}]}
    requests_mock.post(f"{BASE}/Task/$transfer", status_code=400, json=outcome)

    data = _post(client).get_json()

    assert data["exchange"]["response"] == {"status": 400, "body": outcome}
    assert data["result"]["code"] is None and data["result"]["severity"] == "danger"
    assert "Boom" in data["result"]["message"]


def test_transfer_unknown_requisition_is_404(client, requests_mock):
    mock_requisition(requests_mock, groups=[], includes=[])
    op = requests_mock.post(f"{BASE}/Task/$transfer", json={})
    assert _post(client).status_code == 404 and not op.called


@pytest.mark.parametrize("status", [401, 403])
def test_transfer_auth_refusal_explains_the_account_is_not_permitted(client, requests_mock, status):
    # The IG reports client-system refusal as HTTP 401/403, not as a transfer result code.
    mock_requisition(requests_mock, groups=[group_task()], children=[child("c1", "s1")], service_requests=[sr("s1")])
    requests_mock.get(f"{BASE}/Organization/kununurra-pathology", json=KUNUNURRA)
    requests_mock.post(f"{BASE}/Task/$transfer", status_code=status, json={
        "resourceType": "OperationOutcome", "issue": [{"severity": "error", "code": "processing",
                                                       "diagnostics": "Access denied"}]})

    result = _post(client).get_json()["result"]

    assert result["code"] is None and result["severity"] == "danger"
    assert "Access denied" in result["message"] and "filler" in result["message"]


def test_tied_group_tasks_are_those_sharing_the_newest_authored_on():
    from transfer import tied_group_tasks
    old = group_task("old", authored="2026-08-01T00:00:00+10:00")
    a = group_task("a", authored="2026-08-26T09:45:00+10:00")
    b = group_task("b", authored="2026-08-25T23:45:00+00:00")  # same instant as a
    assert {t["id"] for t in tied_group_tasks([old, a, b])} == {"a", "b"}
    assert [t["id"] for t in tied_group_tasks([old, a])] == ["a"]


def test_lookup_warns_when_one_requisition_identifies_several_requests(client, requests_mock):
    # Seen live: ORD-20260826-0001 is used by two group Tasks for two different patients with the
    # same authoredOn; the server answers request-data-issue.
    a = group_task("a", "ORD-1", OTHER, authored="2026-08-26T09:45:00+10:00")
    b = group_task("b", "ORD-1", OTHER, authored="2026-08-26T09:45:00+10:00")
    b["for"] = {"reference": "Patient/p2"}
    mock_requisition(requests_mock, groups=[a, b], children=[child("c1", "s1", parent="a")],
                     service_requests=[sr("s1")])

    data = client.get("/api/transfer/lookup?requisition=ORD-1", headers=HEADERS).get_json()

    assert data["ambiguous"] is True
    assert data["warning"]["code"] == "request-data-issue"
    assert "2 group Tasks" in data["warning"]["message"] and "2 different patients" in data["warning"]["message"]


def test_placer_cancellation_still_outranks_ambiguity(client, requests_mock):
    a = group_task("a", authored="2026-08-26T09:45:00+10:00")
    b = group_task("b", authored="2026-08-26T09:45:00+10:00")
    mock_requisition(requests_mock, groups=[a, b], children=[child("c1", "s1", "cancelled", parent="a")],
                     service_requests=[sr("s1", status="revoked")])

    data = client.get("/api/transfer/lookup?requisition=26-334580", headers=HEADERS).get_json()

    assert data["warning"]["code"] == "request-cancelled-placer"
