"""The patient list explains a FHIR server failure instead of answering with a bare 500."""
import os

import pytest
import requests

os.environ["TESTING"] = "true"

BASE = "https://fhir.test/fhir"
HEADERS = {"X-FHIR-Server-URL": BASE, "HX-Request": "true"}
TABLE_BODY = {**HEADERS, "HX-Target": "patients-table-body"}
PATIENT = {"resourceType": "Patient", "id": "p1", "name": [{"given": ["Ada"], "family": "Lovelace"}]}


def _outcome(text):
    return {"resourceType": "OperationOutcome",
            "issue": [{"severity": "error", "code": "processing", "diagnostics": text}]}


@pytest.fixture
def client():
    from app import app
    app.config["TESTING"] = True
    app.config["LOGIN_DISABLED"] = True
    with app.test_client() as c:
        yield c


def test_spaces_around_the_server_url_are_ignored(client, requests_mock):
    requests_mock.get(f"{BASE}/Patient", json={"resourceType": "Bundle", "entry": [{"resource": PATIENT}]})

    resp = client.get("/fhir/Patients", headers={**HEADERS, "X-FHIR-Server-URL": f"  {BASE} "})

    assert resp.status_code == 200
    assert requests_mock.last_request.url.startswith(f"{BASE}/Patient?")
    assert "Lovelace" in resp.get_data(as_text=True)


def test_a_server_error_shows_its_status_and_diagnostics(client, requests_mock):
    requests_mock.get(f"{BASE}/Patient", status_code=404, reason="Not Found",
                      json=_outcome("Unknown resource type 'Patient' - Server knows how to handle: []"))

    resp = client.get("/fhir/Patients", headers=HEADERS)
    html = resp.get_data(as_text=True)

    assert resp.status_code == 200
    assert "404 Not Found" in html
    assert "Unknown resource type" in html
    assert "Check the server URL" in html


def test_rejected_credentials_are_explained(client, requests_mock):
    requests_mock.get(f"{BASE}/Patient", status_code=401, reason="Unauthorized", json=_outcome("Unauthorized"))

    html = client.get("/fhir/Patients", headers=HEADERS).get_data(as_text=True)

    assert "401 Unauthorized" in html
    assert "Check the username and password" in html


def test_an_html_error_page_is_left_out_of_the_message(client, requests_mock):
    requests_mock.get(f"{BASE}/Patient", status_code=401, reason="Unauthorized",
                      text="<html><body>Login required</body></html>", headers={"Content-Type": "text/html"})

    html = client.get("/fhir/Patients", headers=HEADERS).get_data(as_text=True)

    assert "401 Unauthorized" in html
    assert "Login required" not in html


def test_an_unreachable_server_is_explained(client, requests_mock):
    requests_mock.get(f"{BASE}/Patient", exc=requests.exceptions.ConnectTimeout("timed out"))

    resp = client.get("/fhir/Patients", headers=HEADERS)
    html = resp.get_data(as_text=True)

    assert resp.status_code == 200
    assert "Could not reach the FHIR server" in html
    assert "ConnectTimeout" in html


def test_a_failed_name_search_is_explained(client, requests_mock):
    requests_mock.get(f"{BASE}/Patient", status_code=500, reason="Server Error", json=_outcome("HAPI-0389: boom"))

    html = client.get("/fhir/Patients?q=ada", headers=HEADERS).get_data(as_text=True)

    assert "500 Server Error" in html
    assert "HAPI-0389: boom" in html


def test_a_table_body_refresh_shows_the_error_as_a_row(client, requests_mock):
    requests_mock.get(f"{BASE}/Patient", status_code=404, reason="Not Found", text="no such path")

    resp = client.get("/fhir/Patients?page=2", headers=TABLE_BODY)
    html = resp.get_data(as_text=True)

    assert resp.status_code == 200
    assert resp.headers["X-Total-Pages"] == "1"
    assert "<tr" in html and "404 Not Found" in html
    assert "No Patients Found" not in html
