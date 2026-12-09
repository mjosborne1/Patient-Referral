# Tasks: FHIR Connection Profiles

## 1. Tests (pytest, rendered templates)

- [x] 1.1 Every sidebar page (`/`, `/airport`, `/filler`, `/filler/imaging`, `/directory/import`) renders `#fhirProfileSelect` and loads `fhir_profiles.js`
- [x] 1.2 The settings modal renders the profile toolbar (selector, New, Duplicate, Delete, Name, Save & use)
- [x] 1.3 The airport page no longer has its own `fhirServerModal`, `saveFhirSettings` or `fhirServerUrl` key

## 2. Implementation

- [x] 2.1 `static/fhir_profiles.js`: storage, migrate, apply, activate, sidebar dropdown
- [x] 2.2 Sidebar selector row, plus CSS (`:focus-within`)
- [x] 2.3 Settings modal toolbar and editor logic (save, save & use, duplicate, delete, SMART launch)
- [x] 2.4 Remove the airport's outdated modal and legacy key

## 3. Follow-up: shared `fhirHeaders()`

- [x] 3.1 `fhirHeaders(extra)` and a single htmx `configRequest` hook in `static/fhir_profiles.js`
- [x] 3.2 Remove the per-page header code from the seven templates (a pytest guard keeps them out)
- [x] 3.3 Browser check: every page's requests carry the active profile's server and credentials

## 4. Verification

- [x] 3.1 Live browser check: migration, duplicate as Filler, switch on airport, request sends the Filler credentials
- [x] 3.2 Full pytest suite
