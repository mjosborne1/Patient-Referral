---
id: add-fhir-connection-profiles
type: proposal
status: draft
created: 2026-12-10
---

# Proposal: Named FHIR Connection Profiles with a Context Selector

## Problem

The FHIR Server Settings modal holds one connection: a server URL, an auth mode and its
credentials. A demo often needs two accounts on the same server:

- a **placer** account to create requests;
- a **filler** account for the fulfilment steps. For example, `Task/$transfer` returns 403
  to the placer account.

Moving between them means retyping the username and password each time, and the retyping can
only be done from the index page.

## Proposed Change

1. **Profiles.**
   - A profile is a named connection: a free-text name, the server URL, the auth mode (none,
     basic or SMART), and the basic credentials or SMART settings.
   - The app does not interpret the name.
   - Profiles are stored in the browser's `localStorage`, under `fhirProfiles`, and
     `activeFhirProfile` names the active one.
2. **Activation.**
   - Making a profile active copies its values into the keys every page already reads
     (`fhir_server_url`, `fhirAuthMode`, `fhirUsername`, `fhirPassword`, `smart_*`).
   - No page's request code changes, and nothing changes on the server.
3. **Context selector.**
   - The shared sidebar shows a profile dropdown on every page that uses it.
   - Choosing another profile makes it active and reloads the page.
4. **Profile editor.** The settings modal gains a toolbar:
   - a profile selector (which profile you are editing);
   - New, Duplicate and Delete;
   - a Name field;
   - Save and Save & use.
5. **Migration.**
   - On first load, an existing single connection becomes one profile and is made active.
   - The profile is named after its username, or "Default" if it has none.
6. **SMART.**
   - Switching profile clears any SMART access token, both in the browser and through
     `/smart/logout`. A token from one context is never sent in another.
   - SMART settings (client ID, scopes, endpoints) are kept per profile.
7. **Shared headers (follow-up, 2026-12-10).**
   - `fhir_profiles.js` provides `fhirHeaders(extra)`, which returns the X-FHIR-* headers for
     the active connection merged over `extra`.
   - The same file adds one `htmx:configRequest` hook that sets those headers on every htmx
     request.
   - The per-page copies are removed: the htmx listeners in index, filler dashboard, filler
     imaging and directory import; `_fillerHeaders`, `bookingFhirHeaders` and airport's
     `getFhirHeaders`; and the inline blocks in `patients.html` and `patient_details.html`.
8. **Clean-up.**
   - Remove the airport page's outdated FHIR settings modal and `saveFhirSettings`.
   - Remove its fallback to the old `fhirServerUrl` key.

## Out of Scope

- Server-side profiles and keeping passwords out of the browser.
- Roles (placer or filler) that the app acts on.
- Per-profile ordering practitioner.
- Per-profile SMART tokens.
