# Design: Requisition Transfer

## Decisions (2026-12-09)

| # | Decision | Choice |
|---|---|---|
| 1 | Who implements the transfer | The FHIR server (`Task/$transfer`, advertised in its CapabilityStatement). The app is a thin client and does not emulate the operation. |
| 2 | Kind guard rail | Hard filtering. The target list holds only orgs whose SNOMED `Organization.type` matches the kind derived from `ServiceRequest.category`, and Flask re-checks before posting. Name-based type guessing is not used. |
| 3 | Placement | An airport modal with two entry points: a top-row button (free-typed requisition) and a per-row icon (requisition filled in) |
| 4 | Refusals the server will make | Inform, don't block. The summary shows a soft warning, Confirm stays enabled, and the server's result code is shown |
| 5 | Requisition input | Value only. The system is resolved by lookup, with a chooser when several match. Autocomplete offers own requisitions only |
| 6 | `organization` parameter | A literal `Organization/<id>` reference plus a display. No profile filter. Unassigned requisitions are shown as "unassigned" |
| 7 | Other placers' requisitions | Allowed (possession authorises, per the IG), but they need a second confirmation, enforced server-side too |

## Operation contract (IG branch ft_fulfilment-transfer, 1.0.1-ci-build)

- `POST [base]/Task/$transfer`, at type level, state-changing.
- IN parameters:
  - `requisition` (1..1, Identifier): the group identifier.
  - `organization` (1..1, Reference to an AU eRequesting Organization).
- OUT parameters:
  - `result` (1..1, Coding): from `http://hl7.org.au/fhir/ereq/CodeSystem/au-erequesting-request-operation-result`.
  - `groupTask` (0..1, Reference): present for `ok` (the new group Task) and for
    `already-fulfiller` (the existing group Task).
- Result codes, in the server's evaluation order:
  1. `requisition-not-found`
  2. `organisation-not-found`
  3. `request-cancelled-placer`
  4. `request-data-issue`
  5. `already-fulfiller`
  6. `fulfilment-active-elsewhere`
  7. `fulfilment-completed`
  8. `ok`

  An authorisation failure is an HTTP 401 or 403, not a result code.
- **Current fulfilment:** the newest group Task by `authoredOn`, with its `partOf` children.
  Status does not decide which set is current.

## App-side lookup

1. `GET Task?_tag=…|fulfilment-task-group&group-identifier=<value>&_include=Task:owner&_include=Task:patient`.
   - Hits are grouped by `groupIdentifier.system`. More than one system → the user chooses.
   - Ties on `authoredOn` are broken by `meta.lastUpdated`, and the summary warns that the
     current fulfilment is ambiguous. One placer's test data on the Sparked server has five group
     Tasks for one requisition with identical `authoredOn`.
2. `GET Task?part-of=Task/<current>&_include=Task:focus`: the child Tasks and their
   ServiceRequests (Task Communication Request children are ignored for the kind).
3. **Kind:** each ServiceRequest's category is classified:
   - SNOMED `108252007` → pathology;
   - `363679005` → radiology.

   All the same → that kind. Otherwise the request is `mixed` (or `unknown` if none is
   classified), and the transfer is refused.
4. **Predicted refusal** (a soft warning that ignores the target). The server's order is
   followed:
   - every SR revoked → `request-cancelled-placer`;
   - a child `rejected` with `request-data-issue`, or `cancelled` with its SR not revoked →
     `request-data-issue`;
   - a child `in-progress` or `on-hold` → `fulfilment-active-elsewhere`;
   - a child `completed` → `fulfilment-completed`.

   The UI separately notes `already-fulfiller` when the chosen target is the current owner.

## Targets

`GET Organization?type=http://snomed.info/sct|<codes>&_count=200`:

- pathology codes: `310074003`, `309950003`;
- radiology codes: `708175003`, `284546000`, `722174002`, `722171005`.

These are the same lists the airport board uses (now in `transfer.py`). On the Sparked server
that gives 19 pathology and 18 radiology orgs.

## Own requisitions

`OWN_REQUISITION_SYSTEM` (env, default `http://myclinic.example.org.au/identifier`) is the
system that `bundler.py` and `referral_bundler.py` write to `Task.groupIdentifier`.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/transfer/requisitions` | Autocomplete: distinct own requisition values |
| GET | `/api/transfer/lookup?requisition=&system=` | Summary, or a system chooser |
| GET | `/api/transfer/targets?kind=` | Same-kind Organizations |
| POST | `/api/transfer` | Guard rails, then `Task/$transfer`; returns the exchange and the interpreted result |

## Findings

- The live server (Smile CDR 2026.11.R01) advertises `Task` operations `transfer`,
  `patient-view` and `patient-view-all`, and the `ServiceRequest` operation `filler-view`.
- 73 of 83 group Tasks reference their owner literally; 10 have no owner (the unassigned flow).
- **Live run, 2026-12-09:** `$transfer` of `26-334580` to `kununurra-pathology` as `erequest-placer`
  returned **HTTP 403** (OperationOutcome "Access denied"). Nothing changed: the group Task is still
  versionId 1, owned by Bathurst. The server lets only filler-side accounts call the operation,
  which matches the IG (the receiving filler invokes it). The app now explains 401/403 and points
  to FHIR Server Settings. A successful run needs a filler-capable account.
