"""Named FHIR connection profiles: the sidebar context selector and the settings modal editor."""
import os

import pytest

os.environ["TESTING"] = "true"

SIDEBAR_PAGES = ["/", "/airport", "/filler", "/filler/imaging", "/directory/import"]


@pytest.fixture
def client():
    from app import app
    app.config["TESTING"] = True
    app.config["LOGIN_DISABLED"] = True
    with app.test_client() as c:
        yield c


@pytest.mark.parametrize("path", SIDEBAR_PAGES)
def test_every_sidebar_page_has_the_profile_selector(client, path):
    html = client.get(path).get_data(as_text=True)

    assert 'id="fhirProfileSelect"' in html
    assert "fhir_profiles.js" in html


def test_settings_modal_has_the_profile_toolbar(client):
    html = client.get("/").get_data(as_text=True)

    for element_id in ("settingsProfileSelect", "profileNewBtn", "profileDuplicateBtn",
                       "profileDeleteBtn", "profileNameInput", "profileSaveUseBtn"):
        assert f'id="{element_id}"' in html, element_id


def test_airport_has_no_outdated_settings_modal(client):
    html = client.get("/airport").get_data(as_text=True)

    assert 'id="fhirServerModal"' not in html
    assert "saveFhirSettings" not in html
    assert "'fhirServerUrl'" not in html


# ── Shared fhirHeaders() helper ────────────────────────────────────────────────
from pathlib import Path  # noqa: E402

TEMPLATES = Path(__file__).resolve().parent.parent / "templates"
PROFILES_JS = Path(__file__).resolve().parent.parent / "static" / "fhir_profiles.js"
HEADER_PAGES = ["index.html", "airport.html", "filler_dashboard.html", "filler_imaging.html",
                "directory_import.html", "patients.html", "patient_details.html"]


def test_fhir_profiles_js_provides_fhir_headers_and_the_htmx_hook():
    js = PROFILES_JS.read_text()

    assert "window.fhirHeaders = fhirHeaders" in js
    assert "htmx:configRequest" in js


@pytest.mark.parametrize("template", HEADER_PAGES)
def test_pages_use_the_shared_helper_instead_of_their_own_copy(template):
    html = (TEMPLATES / template).read_text()

    assert "X-FHIR-Username" not in html
    assert "X-FHIR-Server-URL" not in html
    assert "htmx:configRequest" not in html
    for old_helper in ("getFhirHeaders", "_fillerHeaders", "bookingFhirHeaders"):
        assert old_helper not in html
