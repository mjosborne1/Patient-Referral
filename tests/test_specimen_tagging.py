"""Specimen per request: tube presets, suggestions, and one Specimen per tube in the bundle."""
import json
import os

import pytest
import requests

os.environ["TESTING"] = "true"

import specimen  # noqa: E402
from bundler import create_request_bundle  # noqa: E402

FBC = {"code": "26604007", "display": "Full blood count"}
TSH = {"code": "313440008", "display": "Serum TSH measurement"}
URINE_MCS = {"code": "401324008", "display": "Urine microscopy, culture and sensitivities"}


def no_snomed(code):
    return []


# ── Suggestions ──────────────────────────────────────────────────────────────

def test_the_usual_tube_comes_first():
    assert specimen.suggest_preset(FBC["code"], FBC["display"], no_snomed) == ("edta", "usual tube")
    assert specimen.suggest_preset(TSH["code"], TSH["display"], no_snomed) == ("sst", "usual tube")
    assert specimen.suggest_preset("3116009", "Blood coagulation panel", no_snomed) == ("citrate", "usual tube")


def test_snomed_has_specimen_is_used_when_the_test_has_no_usual_tube():
    def urine_ancestors(code):
        return [("122575003", "Urine specimen"), ("123038009", "Specimen")]

    assert specimen.suggest_preset("999001", "Some urine assay", urine_ancestors) == ("urine", "SNOMED: Urine specimen")


def test_a_snomed_specimen_shared_by_several_presets_is_not_a_suggestion():
    def plasma(code):
        return [("119361006", "Plasma specimen"), ("123038009", "Specimen")]

    assert specimen.suggest_preset("999002", "Mystery assay", plasma) == (None, None)


def test_a_name_hint_is_the_last_resort():
    assert specimen.suggest_preset("999003", "Serum zinc measurement", no_snomed) == ("sst", "name: serum")
    assert specimen.suggest_preset("999004", "Swab for culture", no_snomed) == ("swab", "name: swab")


def test_no_suggestion_when_nothing_matches():
    assert specimen.suggest_preset("999005", "Mystery assay", no_snomed) == (None, None)


def test_a_failing_snomed_lookup_falls_through_to_the_name_hint():
    def broken(code):
        raise requests.exceptions.ConnectTimeout("down")

    assert specimen.suggest_preset("999006", "Urine albumin", broken) == ("urine", "name: urine")


# ── Routes ───────────────────────────────────────────────────────────────────

@pytest.fixture
def client(monkeypatch):
    from app import app
    app.config["TESTING"] = True
    app.config["LOGIN_DISABLED"] = True
    monkeypatch.setattr(specimen, "snomed_specimen_ancestors", no_snomed)
    with app.test_client() as c:
        yield c


def test_presets_route_lists_the_tubes(client):
    presets = client.get("/api/specimens/presets").get_json()

    assert [p["key"] for p in presets] == ["edta", "sst", "lihep", "citrate", "fluoride", "urine", "swab", "other"]
    edta = presets[0]
    assert edta["label"] == "EDTA (lavender)"
    assert edta["type"] == {"code": "258580003", "display": "Whole blood specimen"}


def test_suggest_route_returns_a_preset_and_reason_per_test(client):
    body = client.post("/api/specimens/suggest",
                       json={"tests": [FBC, TSH, {"code": "999005", "display": "Mystery assay"}]}).get_json()

    assert body["suggestions"] == [
        {"preset": "edta", "reason": "usual tube"},
        {"preset": "sst", "reason": "usual tube"},
        {"preset": None, "reason": None},
    ]


# ── Bundle ───────────────────────────────────────────────────────────────────

def _form(tests, specimens=None, collected=True):
    form = {"patient_id": "test-patient-123", "requester": "dr-test", "organisation": "lab-1",
            "requestCategory": "Pathology", "selectedTests": json.dumps(tests),
            "selectedReasons": json.dumps([{"code": "182817000", "display": "Routine check"}])}
    if collected:
        form["specimenCollected"] = "true"
    if specimens is not None:
        form["specimens"] = json.dumps(specimens)
    return form


def _by_type(bundle, resource_type):
    return [e for e in bundle["entry"] if e.get("resource", {}).get("resourceType") == resource_type]


TUBES = [
    {"key": "S1", "preset": "edta", "methodCode": "28520004", "methodDisplay": "Venepuncture",
     "collected": "2026-12-10T09:30"},
    {"key": "S2", "preset": "sst", "methodCode": "28520004", "methodDisplay": "Venepuncture",
     "collected": "2026-12-10T09:31"},
]
TAGGED = [{**FBC, "display_sequence": 1, "specimen": "S1"},
          {**TSH, "display_sequence": 2, "specimen": "S2"},
          {**URINE_MCS, "display_sequence": 3, "specimen": ""}]


def test_each_tube_becomes_one_specimen_with_type_container_and_additive():
    bundle = create_request_bundle(_form(TAGGED, TUBES))

    specimens = [e["resource"] for e in _by_type(bundle, "Specimen")]
    assert len(specimens) == 2
    edta, sst = specimens
    assert edta["status"] == "available"
    assert edta["type"]["coding"][0]["code"] == "258580003"
    assert edta["container"][0]["type"]["coding"][0]["code"] == "706052002"
    assert edta["container"][0]["additiveCodeableConcept"]["coding"][0]["code"] == "EDTK"
    assert edta["collection"]["collectedDateTime"].startswith("2026-12-10T09:30")
    assert edta["collection"]["method"]["coding"][0]["code"] == "28520004"
    assert sst["type"]["coding"][0]["code"] == "119364003"
    assert sst["container"][0]["additiveCodeableConcept"]["coding"][0]["code"] == "SST"


def test_each_service_request_references_only_its_tagged_tube():
    bundle = create_request_bundle(_form(TAGGED, TUBES))

    url_of = {e["resource"]["type"]["coding"][0]["code"]: e["fullUrl"] for e in _by_type(bundle, "Specimen")}
    by_code = {e["resource"]["code"]["coding"][0]["code"]: e["resource"] for e in _by_type(bundle, "ServiceRequest")}
    assert [s["reference"] for s in by_code["26604007"]["specimen"]] == [url_of["258580003"]]
    assert [s["reference"] for s in by_code["313440008"]["specimen"]] == [url_of["119364003"]]
    assert "specimen" not in by_code["401324008"]


def test_an_other_tube_uses_the_chosen_specimen_type_without_a_container():
    other = [{"key": "S1", "preset": "other", "typeCode": "119339001", "typeDisplay": "Stool specimen"}]
    bundle = create_request_bundle(_form([{**FBC, "specimen": "S1"}], other))

    [entry] = _by_type(bundle, "Specimen")
    assert entry["resource"]["type"]["coding"][0]["code"] == "119339001"
    assert "container" not in entry["resource"]


def test_unticked_specimen_collected_sends_no_specimens():
    bundle = create_request_bundle(_form(TAGGED, TUBES, collected=False))

    assert _by_type(bundle, "Specimen") == []
    assert all("specimen" not in e["resource"] for e in _by_type(bundle, "ServiceRequest"))


def test_the_single_specimen_form_still_links_every_request():
    form = _form([FBC, TSH])
    form.update({"specimenType": "Blood", "specimenTypeCode": "119297000"})

    bundle = create_request_bundle(form)

    [entry] = _by_type(bundle, "Specimen")
    assert all(sr["resource"]["specimen"][0]["reference"] == entry["fullUrl"]
               for sr in _by_type(bundle, "ServiceRequest"))


# ── Preset codes (network) ───────────────────────────────────────────────────

def test_preset_codes_are_valid_on_ontoserver():
    tx = "https://r4.ontoserver.csiro.au/fhir"
    try:
        for preset in specimen.PRESETS:
            if preset["key"] == "other":
                continue
            r = requests.get(f"{tx}/ValueSet/$validate-code", timeout=20, params={
                "url": "https://healthterminologies.gov.au/fhir/ValueSet/specimen-type-1",
                "system": "http://snomed.info/sct", "code": preset["type"]["code"]})
            result = {p["name"]: p.get("valueBoolean") for p in r.json().get("parameter", [])}
            assert result.get("result") is True, preset["key"]
            r = requests.get(f"{tx}/CodeSystem/$lookup", timeout=20, params={
                "system": "http://snomed.info/sct", "code": preset["container"]["code"]})
            assert r.status_code == 200, preset["key"]
    except requests.RequestException:
        pytest.skip("Ontoserver unreachable")
