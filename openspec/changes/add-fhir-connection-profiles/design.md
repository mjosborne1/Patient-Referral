# Design: FHIR Connection Profiles

## Decisions (grill-me, 2026-12-10)

| # | Question | Decision |
|---|----------|----------|
| 1 | Where are profiles stored? | Browser `localStorage`. Activating a profile copies it into the existing active keys. |
| 2 | Plain connection, or connection plus role? | Plain named connection. The name is a label only. |
| 3 | Where is the selector? | A dropdown in the shared sidebar on every page that uses it. Profiles are edited in the settings modal, whose own selector picks the profile to edit. |
| 4 | What happens to existing settings? | They become one active profile, named after the username or "Default". |
| 5 | SMART token on switch? | Cleared, in both the browser and the session. SMART settings stay per profile. |
| 6 | Clean-up scope? | `static/fhir_profiles.js` plus removing airport's outdated modal. Per-page header code is unchanged. |
| 7 | Editing behaviour? | Save, Save & use, Duplicate, and Delete with confirmation; names are unique and not blank. |
| 8 | Delivery? | OpenSpec, pytest template tests, implementation, a live browser check, then push to `main`. |

## Storage

```js
localStorage.fhirProfiles = JSON.stringify([
  {name, url, authMode, username, password,
   smartClientId, smartScopes, smartAuthUrl, smartTokenUrl}
]);
localStorage.activeFhirProfile = "<name>";
```

The keys that pages read stay as they are:

- `fhir_server_url`
- `fhirAuthMode`
- `fhirUsername`, `fhirPassword`
- `smart_client_id`, `smart_scopes`, `smart_auth_url`, `smart_token_url`

`FhirProfiles.apply(profile)` writes these keys. Empty values are removed rather than stored
as empty strings. It also removes the legacy `useFhirAuth` key.

## Behaviour

- **Migration (`FhirProfiles.migrate`).**
  - Runs on every page load from the sidebar script.
  - It only acts when `fhirProfiles` is absent.
  - If `fhir_server_url` (or the legacy `fhirServerUrl`) or `fhirUsername` is set, it builds a
    profile from the current keys and makes it active.
  - Otherwise it stores an empty list, and the app keeps its defaults.
- **Switching (`FhirProfiles.activate(name)`).**
  1. Apply the profile and set `activeFhirProfile`.
  2. Remove `smart_access_token` and `smart_patient_id`.
  3. `POST /smart/logout`.
  4. Reload the page.
- **Save, editing the active profile.** Re-applies it, so the active keys never go stale, but
  does not clear a SMART token.
- **Delete the active profile.**
  - The first remaining profile becomes active.
  - If none remain, the active keys are removed and the app falls back to its defaults (no
    custom server, so `.env` applies).
- **SMART Launch from the modal.** Saves the edited profile and makes it active before
  redirecting, as the old modal wrote the active keys.

## Sidebar

- The sidebar is 70 px wide and expands on hover. The selector row shows a plug icon and, when
  expanded, a small `<select>`.
- `.sidebar:focus-within` keeps the sidebar expanded while the native select is open.
- A title tooltip on the icon names the active profile, so it is visible when the sidebar is
  collapsed.
- With no profiles, the dropdown shows "Default".
