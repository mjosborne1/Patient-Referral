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
