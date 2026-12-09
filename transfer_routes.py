"""Airport-board routes for transferring a requisition to another filler with Task/$transfer.

Guard rails enforced here, before the operation is called:
- the target organisation's SNOMED type must match the request kind (pathology to pathology);
- a requisition placed by another system needs an explicit confirmation.
Every other refusal is left to the server, whose result code is passed back.
"""
import logging
import os

import requests
from flask import Blueprint, jsonify, request
from flask_login import login_required

from fhirutils import get_fhir_auth_credentials, get_fhir_bearer_token, get_fhir_server_url
from transfer import (GROUP_TAG, ORG_TYPE_CODES, SCT, business_status, current_fulfilment, focus_id,
                      interpret_result, org_kind, outcome_message, own_requisition_system,
                      predicted_refusal, request_kind, tied_group_tasks, transfer_parameters,
                      RESULT_MESSAGES)

transfer_bp = Blueprint("transfer", __name__)

HPIO_SCOPED_ORDER_NAMESPACE = 'http://ns.electronichealth.net.au/id/hpio-scoped/order/1.0/'


class FhirError(Exception):
    def __init__(self, status, body):
        super().__init__(f"FHIR {status}")
        self.status, self.body = status, body


def _kwargs():
    headers = {'Accept': 'application/fhir+json'}
    kwargs = {'headers': headers, 'timeout': 20,
              'verify': os.environ.get('FHIR_VERIFY_SSL', 'true').lower() not in ('false', '0', 'no')}
    bearer = get_fhir_bearer_token()
    if bearer:
        headers['Authorization'] = f'Bearer {bearer}'
    else:
        auth = get_fhir_auth_credentials()
        if auth:
            kwargs['auth'] = auth
    return kwargs


def _base():
    return get_fhir_server_url().rstrip('/')


def _body(resp):
    try:
        return resp.json()
    except ValueError:
        return {'text': resp.text[:2000]}


def _get(path, params=None):
    resp = requests.get(f"{_base()}/{path}", params=params, **_kwargs())
    if resp.status_code != 200:
        raise FhirError(resp.status_code, _body(resp))
    return resp.json()


def _resources(bundle, resource_type=None):
    return [e['resource'] for e in bundle.get('entry', [])
            if 'resource' in e and (resource_type is None or e['resource'].get('resourceType') == resource_type)]


def _is_group_task(resource):
    system, code = GROUP_TAG.split('|')
    return resource.get('resourceType') == 'Task' and any(
        t.get('system') == system and t.get('code') == code for t in resource.get('meta', {}).get('tag', []))


def _hpio(org):
    return next((i.get('value') for i in org.get('identifier', []) if i.get('system', '').endswith('/hpio/1.0')), '')


def _system_label(system):
    if system.startswith(HPIO_SCOPED_ORDER_NAMESPACE):
        return f"Placer HPI-O {system[len(HPIO_SCOPED_ORDER_NAMESPACE):]}"
    if system == own_requisition_system():
        return f"This app ({system})"
    return system


def _patient_name(patient):
    names = patient.get('name') or []
    name = next((n for n in names if n.get('use') == 'official'), names[0] if names else {})
    return ' '.join(name.get('given', []) + [name.get('family', '')]).strip() or name.get('text', '')


def _lookup(value, system=None):
    """Resolve a requisition value to its current fulfilment. Returns (http_status, payload)."""
    groups_bundle = _get('Task', [('_tag', GROUP_TAG), ('group-identifier', value),
                                  ('_include', 'Task:owner'), ('_include', 'Task:patient'), ('_count', '200')])
    resources = _resources(groups_bundle)
    groups = [r for r in resources if _is_group_task(r)
              and r.get('groupIdentifier', {}).get('value') == value]
    if system:
        groups = [g for g in groups if g['groupIdentifier'].get('system') == system]
    if not groups:
        return 404, {'status': 'not-found', 'requisition': value}

    systems = {}
    for g in groups:
        systems.setdefault(g['groupIdentifier'].get('system', ''), []).append(g)
    if len(systems) > 1:
        return 200, {'status': 'choose-system', 'requisition': value, 'systems': [
            {'system': s, 'label': _system_label(s), 'count': len(ts)} for s, ts in sorted(systems.items())]}

    current, ambiguous = current_fulfilment(groups)
    by_ref = {f"{r['resourceType']}/{r.get('id')}": r for r in resources}

    children_bundle = _get('Task', [('part-of', f"Task/{current['id']}"), ('_include', 'Task:focus'),
                                    ('_count', '200')])
    children = [t for t in _resources(children_bundle, 'Task') if not _is_group_task(t)]
    srs = {sr['id']: sr for sr in _resources(children_bundle, 'ServiceRequest')}
    dr_children = [t for t in children if focus_id(t)]
    service_requests = [srs[focus_id(t)] for t in dr_children if focus_id(t) in srs]

    owner = None
    owner_ref = current.get('owner', {}).get('reference')
    if owner_ref:
        owner_org = by_ref.get(owner_ref, {})
        owner = {'reference': owner_ref, 'id': owner_ref.split('/')[-1],
                 'display': owner_org.get('name') or current['owner'].get('display') or owner_ref}

    patient = by_ref.get(current.get('for', {}).get('reference', ''), {})
    refusal = predicted_refusal(service_requests, dr_children)
    warning = {'code': refusal, 'message': RESULT_MESSAGES[refusal][1]} if refusal else None
    if ambiguous and refusal != 'request-cancelled-placer':  # data issues come next in the server's order
        tied = tied_group_tasks(groups)
        patients = {t.get('for', {}).get('reference') for t in tied}
        warning = {'code': 'request-data-issue', 'message': (
            f"{len(tied)} group Tasks share the newest authoredOn"
            + (f" for {len(patients)} different patients" if len(patients) > 1 else "")
            + ", so this requisition does not identify a single request. Only one of them is shown here.")}
    gid = current['groupIdentifier']
    return 200, {
        'status': 'found',
        'requisition': gid,
        'own': gid.get('system') == own_requisition_system(),
        'system_label': _system_label(gid.get('system', '')),
        'kind': request_kind(service_requests),
        'group_task': {'id': current['id'], 'status': current.get('status'),
                       'business_status': business_status(current), 'authored_on': current.get('authoredOn')},
        'owner': owner,
        'previous_sets': len(groups) - 1,
        'ambiguous': ambiguous,
        'patient': {'name': _patient_name(patient), 'dob': patient.get('birthDate', '')},
        'tests': [{
            'task_id': t['id'], 'status': t.get('status'), 'business_status': business_status(t),
            'display': (srs.get(focus_id(t), {}).get('code', {}).get('text')
                        or next(iter(srs.get(focus_id(t), {}).get('code', {}).get('coding', [])), {}).get('display')
                        or focus_id(t)),
            'sr_status': srs.get(focus_id(t), {}).get('status'),
        } for t in dr_children],
        'warning': warning,
    }


def _fhir_error_response(err):
    return jsonify({'error': f'FHIR server returned HTTP {err.status}', 'details': err.body}), 502


@transfer_bp.route('/api/transfer/requisitions')
@login_required
def requisitions():
    """Autocomplete: distinct requisition values this app placed (its own groupIdentifier system)."""
    try:
        bundle = _get('Task', [('_tag', GROUP_TAG), ('group-identifier', f"{own_requisition_system()}|"),
                               ('_elements', 'groupIdentifier'), ('_count', '200')])
    except (FhirError, requests.RequestException) as err:
        logging.warning(f"Requisition autocomplete failed: {err}")
        return jsonify([])
    values = {t.get('groupIdentifier', {}).get('value') for t in _resources(bundle, 'Task')}
    return jsonify(sorted(v for v in values if v))


@transfer_bp.route('/api/transfer/lookup')
@login_required
def lookup():
    value = (request.args.get('requisition') or '').strip()
    if not value:
        return jsonify({'error': 'requisition required'}), 400
    try:
        status, payload = _lookup(value, request.args.get('system') or None)
    except FhirError as err:
        return _fhir_error_response(err)
    except requests.RequestException as err:
        return jsonify({'error': f'FHIR server unreachable: {err}'}), 502
    return jsonify(payload), status


@transfer_bp.route('/api/transfer/targets')
@login_required
def targets():
    kind = request.args.get('kind')
    if kind not in ORG_TYPE_CODES:
        return jsonify({'error': f'kind must be one of {sorted(ORG_TYPE_CODES)}'}), 400
    type_param = ','.join(f"{SCT}|{code}" for code in ORG_TYPE_CODES[kind])
    try:
        bundle = _get('Organization', [('type', type_param), ('_count', '200')])
    except FhirError as err:
        return _fhir_error_response(err)
    except requests.RequestException as err:
        return jsonify({'error': f'FHIR server unreachable: {err}'}), 502
    orgs = [{'id': o['id'], 'name': o.get('name') or o['id'], 'kind': kind,
             'hpio': _hpio(o)}
            for o in _resources(bundle, 'Organization') if org_kind(o) == kind]
    return jsonify(sorted(orgs, key=lambda o: o['name'].lower()))


def _refuse(status, code, message):
    return jsonify({'refused': code, 'message': message}), status


@transfer_bp.route('/api/transfer', methods=['POST'])
@login_required
def transfer():
    body = request.get_json(silent=True) or {}
    value, system = (body.get('requisition') or '').strip(), body.get('system') or None
    org_id = (body.get('organization') or '').strip()
    if not value or not org_id:
        return jsonify({'error': 'requisition and organization required'}), 400

    try:
        status, found = _lookup(value, system)
        if status == 404:
            return jsonify(found), 404
        if found['status'] == 'choose-system':
            return _refuse(409, 'choose-system', 'Several systems use this requisition value; choose one.')

        kind = found['kind']
        if kind not in ORG_TYPE_CODES:
            return _refuse(422, 'kind-unclear',
                           f'The request kind is {kind}, so it cannot be matched to an organisation type.')
        try:
            target = _get(f'Organization/{org_id}')
        except FhirError as err:
            if err.status in (404, 410):
                return _refuse(422, 'target-not-found', f'Organization/{org_id} was not found.')
            raise
    except FhirError as err:
        return _fhir_error_response(err)
    except requests.RequestException as err:
        return jsonify({'error': f'FHIR server unreachable: {err}'}), 502

    target_kind = org_kind(target)
    if target_kind != kind:
        return _refuse(422, 'kind-mismatch',
                       f'A {kind} request can only be transferred to a {kind} organisation; '
                       f'{target.get("name", org_id)} is {target_kind or "not typed as pathology or radiology"}.')
    if not found['own'] and not body.get('confirm_other_placer'):
        return _refuse(409, 'confirm-other-placer',
                       f'This requisition was placed by another system ({found["system_label"]}). Confirm to continue.')

    params = transfer_parameters(found['requisition'], org_id, target.get('name') or org_id)
    url = f"{_base()}/Task/$transfer"
    kwargs = _kwargs()
    kwargs['headers']['Content-Type'] = 'application/fhir+json'
    try:
        resp = requests.post(url, json=params, **kwargs)
    except requests.RequestException as err:
        return jsonify({'error': f'FHIR server unreachable: {err}'}), 502

    response_body = _body(resp)
    if resp.ok and isinstance(response_body, dict) and response_body.get('resourceType') == 'Parameters':
        result = interpret_result(response_body)
    else:
        result = {'code': None, 'display': None, 'severity': 'danger', 'group_task': None,
                  'message': outcome_message(resp.status_code, response_body)}
    logging.info(f"$transfer {value} -> Organization/{org_id}: HTTP {resp.status_code} {result['code']}")
    return jsonify({
        'kind': kind,
        'target': {'id': org_id, 'name': target.get('name') or org_id, 'hpio': _hpio(target)},
        'previous_owner': found['owner'],
        'result': result,
        'exchange': {'request': {'method': 'POST', 'url': url, 'body': params},
                     'response': {'status': resp.status_code, 'body': response_body}},
    })
