# Tasks: Specimen per Request

## 1. Tests first

- [x] 1.1 `specimen.suggest_preset`: usual tube, then SNOMED has-specimen, then name hint, else none
- [x] 1.2 `/api/specimens/presets` and `/api/specimens/suggest`
- [x] 1.3 Bundler: one Specimen per tube (type, container, additive, collected, `available`); each ServiceRequest references only its tagged tube; tubeless and unticked give no `specimen`; the legacy single specimen still works
- [x] 1.4 Preset codes valid on Ontoserver (skipped when offline)

## 2. Implementation

- [x] 2.1 `specimen.py` (presets, usual tubes, hints, Specimen resource builder)
- [x] 2.2 Routes in `app.py`
- [x] 2.3 Bundler per-tube Specimens and per-ServiceRequest references
- [x] 2.4 `static/specimen_tagging.js` and the form: specimen cards, tests table, suggestions, confirmation, submit guard

## 3. Verification

- [x] 3.1 Browser: EDTA and SST tubes; FBC, TSH and Urine MCS; accept the suggestions; submit to Sparked; the airport board shows the tubes
- [x] 3.2 Full pytest suite
