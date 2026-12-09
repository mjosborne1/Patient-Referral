---
id: add-requisition-transfer
type: proposal
status: draft
scenario-steps: ["fulfilment transfer"]
created: 2026-12-09
ig: AU eRequesting 1.0.1-ci-build, branch ft_fulfilment-transfer (Task/$transfer, trial-use, maturity 0)
---

# Proposal: Transfer a Requisition to Another Filler from the Airport Board

## Problem

The AU eRequesting IG branch `ft_fulfilment-transfer` adds the
[`$transfer`](https://build.fhir.org/ig/hl7au/au-fhir-erequesting/branches/ft_fulfilment-transfer/en/OperationDefinition-au-erequesting-transfer.html)
operation (`POST [base]/Task/$transfer`). A patient takes a request's group identifier (the
barcode) to a filler of their choice. That filler calls the operation, and the server moves
the whole fulfilment to the new organisation:

- the previous Task set is cancelled with `request-transferred`;
- a new set is created with `transferred-request`, owned by the new organisation.

The demo FHIR server (`smile.sparked-fhir.com/ereq`) already advertises the operation. The app
has no way to call it.

## Proposed Change

Add a **Transfer** modal to the airport board (`/airport`).

1. **Entry points.**
   - A "Transfer request" button in the airport's top row, for a free-typed requisition.
     Autocomplete offers only this app's own requisitions.
   - A "Transfer" icon on each group-Task row, which opens the modal with that row's
     requisition filled in.
2. **Look up the requisition.** You type the group identifier value only. The app searches
   group Tasks by `group-identifier`. If more than one system matches, you choose one. The
   current fulfilment is the newest group Task by `authoredOn`. The summary shows:
   - the patient, the tests and the request **kind** (from `ServiceRequest.category`);
   - the current owner (or "unassigned"), and each child Task's status;
   - a soft warning when the server is likely to refuse the transfer.
3. **Pick the target.** The list holds only Organizations whose SNOMED `type` matches the
   request kind (**hard filtering**). The current owner is included and labelled, so the
   `already-fulfiller` result can be demonstrated.
4. **Guard rails, enforced by Flask before `$transfer` is called:**
   - The request kind and the target's kind must match. Pathology goes to pathology and
     radiology to radiology; mixed or unknown kinds are refused.
   - A requisition placed by another system (any `groupIdentifier.system` other than this
     app's) needs an explicit second confirmation.
5. **Call the operation.** The request is `Parameters`:
   - `requisition`: the full Identifier (system, PGN type, value) copied from the group Task;
   - `organization`: a literal `Organization/<id>` reference with a display.
6. **Show the outcome.**
   - A coloured banner gives the result code in plain English, with a `groupTask` link.
   - A collapsible **FHIR exchange** panel shows the request and response `Parameters`
     (or OperationOutcome) verbatim.
   - On `ok`, the board switches to the target organisation and highlights the new group Task.

## Out of Scope

- Emulating `$transfer` on servers that lack it. The server owns the transfer logic.
- Filtering targets on the `au-erequesting-organization` profile claim.
- Partial fulfilment (the IG lists it as future work).
