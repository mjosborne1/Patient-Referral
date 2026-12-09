"""Pure logic for transferring a requisition with Task/$transfer (AU eRequesting, ft_fulfilment-transfer).

The server owns the transfer itself; this module only derives what the airport board needs to
decide and explain it: the request kind, the current fulfilment, a predicted refusal, the
operation's Parameters, and a plain-English reading of its result.
"""
import os
from datetime import datetime, timezone

SCT = "http://snomed.info/sct"
GROUP_TAG = "http://terminology.hl7.org.au/CodeSystem/resource-tag|fulfilment-task-group"
RESULT_SYSTEM = "http://hl7.org.au/fhir/ereq/CodeSystem/au-erequesting-request-operation-result"
DEFAULT_OWN_REQUISITION_SYSTEM = "http://myclinic.example.org.au/identifier"

PATHOLOGY_TYPE_CODES = ['310074003', '309950003']  # Pathology service / Pathology department
RADIOLOGY_TYPE_CODES = ['708175003', '284546000', '722174002', '722171005']  # Radiology/imaging variants
ORG_TYPE_CODES = {'pathology': PATHOLOGY_TYPE_CODES, 'radiology': RADIOLOGY_TYPE_CODES}

# ServiceRequest.category as written by bundler.py
CATEGORY_KIND = {'108252007': 'pathology', '363679005': 'radiology'}

ACTIVE_STATUSES = {'in-progress', 'on-hold'}

# code -> (bootstrap severity, message)
RESULT_MESSAGES = {
    'ok': ('success', 'Transferred. The previous fulfilment was cancelled and a new Task set was '
                      'created for the new organisation.'),
    'already-fulfiller': ('warning', 'That organisation already holds this request. Nothing changed.'),
    'fulfilment-active-elsewhere': ('warning', 'Another organisation is already working on this request '
                                               '(in progress or on hold). Nothing changed.'),
    'fulfilment-completed': ('warning', 'Part of this request has already been completed. Nothing changed.'),
    'request-cancelled-placer': ('danger', 'The requester cancelled every test on this request. Nothing changed.'),
    'request-data-issue': ('danger', 'The server found a data problem with this request. For example, a filler '
                                     'reported a data issue, a test was cancelled without the requester revoking '
                                     'it, or the requisition identifies more than one request. Nothing changed.'),
    'requisition-not-found': ('danger', 'The server does not know this requisition.'),
    'organisation-not-found': ('danger', 'The server does not know that organisation.'),
}


def own_requisition_system():
    return os.environ.get('OWN_REQUISITION_SYSTEM') or DEFAULT_OWN_REQUISITION_SYSTEM


def _codes(concepts):
    return [c.get('code') for concept in concepts or [] for c in concept.get('coding', [])]


def request_kind(service_requests):
    """pathology | radiology from ServiceRequest.category; mixed if they differ; unknown if none classify."""
    kinds = {CATEGORY_KIND.get(code) for sr in service_requests for code in _codes(sr.get('category'))}
    kinds.discard(None)
    if len(kinds) > 1:
        return 'mixed'
    return kinds.pop() if kinds else 'unknown'


def org_kind(org):
    """pathology | radiology from the SNOMED Organization.type code, else None. Names are not trusted."""
    for concept in org.get('type', []):
        for coding in concept.get('coding', []):
            if coding.get('system', SCT) != SCT:
                continue
            for kind, codes in ORG_TYPE_CODES.items():
                if coding.get('code') in codes:
                    return kind
    return None


_KIND_HINTS = {'pathology': ('patholog', 'laborator', 'lab '), 'radiology': ('radiolog', 'imaging', 'x-ray')}


def board_org_type(org):
    """(pathology | radiology | other, display) for the airport board.

    SNOMED type codes decide first, whatever their position among the codings. Without one, text hints
    from the type displays, then the name, are used; a hint naming both kinds (e.g. ABS 8520
    "Pathology and Diagnostic Imaging Services") is ignored.
    """
    kind = org_kind(org)
    if kind:
        display = next((c.get('display') for t in org.get('type', []) for c in t.get('coding', [])
                        if c.get('code') in ORG_TYPE_CODES[kind]), None)
        return kind, display or kind.capitalize()
    hints = [c.get('display', '') for t in org.get('type', []) for c in t.get('coding', [])]
    hints += [t.get('text', '') for t in org.get('type', [])] + [org.get('name', '')]
    for hint in hints:
        lowered = f"{hint.lower()} "
        matched = [k for k, words in _KIND_HINTS.items() if any(w in lowered for w in words)]
        if len(matched) == 1:
            return matched[0], matched[0].capitalize()
    return 'other', ''


def _instant(value):
    if not value:
        return datetime.min.replace(tzinfo=timezone.utc)
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def current_fulfilment(group_tasks):
    """(newest group Task by authoredOn, ambiguous). Ties are broken by meta.lastUpdated and flagged."""
    if not group_tasks:
        return None, False
    ordered = sorted(group_tasks, key=lambda t: (_instant(t.get('authoredOn')),
                                                 _instant(t.get('meta', {}).get('lastUpdated'))),
                     reverse=True)
    newest = _instant(ordered[0].get('authoredOn'))
    ambiguous = sum(1 for t in ordered if _instant(t.get('authoredOn')) == newest) > 1
    return ordered[0], ambiguous


def tied_group_tasks(group_tasks):
    """The group Tasks sharing the newest authoredOn. More than one means the requisition does not
    identify a single current fulfilment."""
    if not group_tasks:
        return []
    newest = max(_instant(t.get('authoredOn')) for t in group_tasks)
    return [t for t in group_tasks if _instant(t.get('authoredOn')) == newest]


def business_status(task):
    concept = task.get('businessStatus') or {}
    codes = _codes([concept])
    return codes[0] if codes else concept.get('text')


def focus_id(task):
    ref = task.get('focus', {}).get('reference', '')
    return ref.split('/')[-1] if ref.startswith('ServiceRequest/') else None


def predicted_refusal(service_requests, child_tasks):
    """The result code the server would likely give regardless of target, or None if eligible.

    Follows the operation's evaluation order: cancelled by placer, data issue, active, completed.
    already-fulfiller depends on the target and is left to the caller.
    """
    srs = {sr.get('id'): sr for sr in service_requests}
    if srs and all(sr.get('status') == 'revoked' for sr in srs.values()):
        return 'request-cancelled-placer'
    live = [t for t in child_tasks if srs.get(focus_id(t), {}).get('status') != 'revoked']
    for task in live:
        if task.get('status') == 'rejected' and business_status(task) == 'request-data-issue':
            return 'request-data-issue'
        if task.get('status') == 'cancelled':
            return 'request-data-issue'
    if any(t.get('status') in ACTIVE_STATUSES for t in live):
        return 'fulfilment-active-elsewhere'
    if any(t.get('status') == 'completed' for t in live):
        return 'fulfilment-completed'
    return None


def transfer_parameters(group_identifier, org_id, org_display):
    return {"resourceType": "Parameters", "parameter": [
        {"name": "requisition", "valueIdentifier": group_identifier},
        {"name": "organization", "valueReference": {"reference": f"Organization/{org_id}",
                                                    "display": org_display}},
    ]}


def interpret_result(parameters):
    """{code, display, severity, message, group_task} from the operation's out Parameters."""
    params = {p.get('name'): p for p in parameters.get('parameter', [])}
    coding = params.get('result', {}).get('valueCoding', {})
    code = coding.get('code')
    severity, message = RESULT_MESSAGES.get(code, ('danger', f'Unrecognised result code: {code}'))
    return {'code': code, 'display': coding.get('display') or code, 'severity': severity,
            'message': message,
            'group_task': params.get('groupTask', {}).get('valueReference', {}).get('reference')}


def outcome_message(status, body):
    """Plain-English summary of a non-2xx response (usually an OperationOutcome)."""
    issues = body.get('issue', []) if isinstance(body, dict) else []
    detail = '; '.join(i.get('diagnostics') or i.get('details', {}).get('text') or i.get('code', '')
                       for i in issues)
    message = f'The server returned HTTP {status}' + (f': {detail}' if detail else '.')
    if status in (401, 403):
        # The IG reports client-system refusal as 401/403, not as a transfer result code.
        message += (' The server did not let this account call $transfer. The receiving filler calls it, '
                    'so connect with a filler system\'s credentials (FHIR Server Settings).')
    return message
