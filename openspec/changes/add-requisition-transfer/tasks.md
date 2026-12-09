# Tasks: Requisition Transfer

Each slice is built test-first (red, then green, then refactor).

## 1. Pure logic (`transfer.py`)

- [x] 1.1 `request_kind(service_requests)` → pathology | radiology | mixed | unknown
- [x] 1.2 `org_kind(org)`, using the SNOMED type codes only
- [x] 1.3 `current_fulfilment(group_tasks)`: newest by `authoredOn`, tie-broken by `lastUpdated`, ambiguity flagged
- [x] 1.4 `predicted_refusal(service_requests, child_tasks)`, following the server's evaluation order
- [x] 1.5 `transfer_parameters(group_identifier, org_id, org_display)`
- [x] 1.6 `interpret_result(parameters)` → code, severity, message, groupTask

## 2. Routes (`transfer_routes.py`)

- [x] 2.1 `GET /api/transfer/requisitions`: own system only, distinct values
- [x] 2.2 `GET /api/transfer/lookup`: not found, system chooser, summary
- [x] 2.3 `GET /api/transfer/targets`: same-kind orgs; an unknown kind → 400
- [x] 2.4 `POST /api/transfer`: kind mismatch, mixed kind and an unconfirmed other placer are refused without calling `$transfer`; the Parameters and the response pass through

## 3. Airport UI

- [x] 3.1 The airport payload carries `placer_group_system`
- [x] 3.2 Modal: requisition input with autocomplete, system chooser, summary, target select and confirm-twice
- [x] 3.3 Top-row button and per-row icon
- [x] 3.4 Result banner and the FHIR exchange panel
- [x] 3.5 On `ok`: switch context and org, then highlight the new group Task

## 4. Verification

- [x] 4.1 `.env.example`: `OWN_REQUISITION_SYSTEM`
- [ ] 4.2 Live smoke run against the Sparked server on an own requisition (with approval); record findings in the design
