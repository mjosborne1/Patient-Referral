"""Specimen per request (openspec/changes/add-specimen-per-request).

A specimen on the order form is one tube or container. Presets give its Specimen.type (from the AU
specimen-type-1 ValueSet), Specimen.container.type (SNOMED) and additive (HL7 v2-0371); codes were
checked on Ontoserver. suggest_preset() proposes the usual tube for a test, which the user confirms.
"""
import datetime
import logging
import re
from functools import lru_cache

import requests

SCT = 'http://snomed.info/sct'
V2_ADDITIVE = 'http://terminology.hl7.org/CodeSystem/v2-0371'
ONTOSERVER = 'https://r4.ontoserver.csiro.au/fhir'
HAS_SPECIMEN = '116686009'

_EVACUATED = {'code': '706052002', 'display': 'Evacuated blood collection tube'}
_PLASMA = {'code': '119361006', 'display': 'Plasma specimen'}

PRESETS = [
    {'key': 'edta', 'label': 'EDTA (lavender)', 'colour': '#9b59b6',
     'type': {'code': '258580003', 'display': 'Whole blood specimen'},
     'container': _EVACUATED,
     'additive': {'code': 'EDTK', 'display': 'Potassium/K EDTA'}},
    {'key': 'sst', 'label': 'SST (gold)', 'colour': '#d4a017',
     'type': {'code': '119364003', 'display': 'Serum specimen'},
     'container': {'code': '1344963002',
                   'display': 'Evacuated blood collection tube with clot activator and gel separator'},
     'additive': {'code': 'SST', 'display': 'Serum Separator Tube (Polymer Gel)'}},
    {'key': 'lihep', 'label': 'Lithium heparin (green)', 'colour': '#2e8b57',
     'type': _PLASMA,
     'container': {'code': '767390000',
                   'display': 'Evacuated blood collection tube with heparin lithium and gel separator'},
     'additive': {'code': 'HEPL', 'display': 'Lithium/Li Heparin'}},
    {'key': 'citrate', 'label': 'Sodium citrate (light blue)', 'colour': '#6cb4e4',
     'type': _PLASMA, 'container': _EVACUATED,
     'additive': {'code': 'C32', 'display': '3.2% Citrate'}},
    {'key': 'fluoride', 'label': 'Fluoride oxalate (grey)', 'colour': '#8c8c8c',
     'type': _PLASMA,
     'container': {'code': '767660003', 'display': 'Evacuated blood collection tube with sodium fluoride'},
     'additive': {'code': 'NAF', 'display': 'Sodium Fluoride'}},
    {'key': 'urine', 'label': 'Urine container', 'colour': '#f1c40f',
     'type': {'code': '122575003', 'display': 'Urine specimen'},
     'container': {'code': '706054001', 'display': 'Urine specimen container'}},
    {'key': 'swab', 'label': 'Swab', 'colour': '#e9ecef',
     'type': {'code': '257261003', 'display': 'Swab'},
     'container': {'code': '1164281000168108', 'display': 'Swab specimen container'}},
    {'key': 'other', 'label': 'Other…', 'colour': '#adb5bd', 'type': None},
]
PRESET_BY_KEY = {p['key']: p for p in PRESETS}

# Usual tube by SNOMED test code: the pathology order sets plus other common AU tests.
USUAL_TUBE = {
    # EDTA
    '26604007': 'edta',      # Full blood count
    '43396009': 'edta',      # Haemoglobin A1c measurement
    '416838001': 'edta',     # Erythrocyte sedimentation rate measurement
    '44608003': 'edta',      # Blood group typing
    '252316009': 'edta',     # Group and save
    # SST
    '444164000': 'sst',      # Urea, electrolytes and creatinine measurement
    '252167001': 'sst',      # Urea and electrolytes
    '26958001': 'sst',       # Liver function test
    '35650009': 'sst',       # Thyroid function test
    '313440008': 'sst',      # Serum TSH measurement
    '104780002': 'sst',      # Lipids measurement
    '252150008': 'sst',      # Fasting lipid profile
    '63476009': 'sst',       # Prostate specific antigen measurement
    '166448005': 'sst',      # Serum oestradiol measurement
    '270972001': 'sst',      # Serum progesterone measurement
    '250660006': 'sst',      # Luteinising hormone/follicle stimulating hormone measurement
    '711358004': 'sst',      # Anti-Mullerian hormone, quantitative
    '269821003': 'sst',      # Serum ferritin measurement
    '271216009': 'sst',      # Serum vitamin B12 measurement
    '12199005': 'sst',       # Vitamin D, 25-hydroxy measurement
    '55235003': 'sst',       # C-reactive protein measurement
    '42950004': 'sst',       # Iron measurement
    '828431000168100': 'sst',  # Total serum calcium, magnesium and phosphate measurement
    '105000003': 'sst',      # Troponin measurement
    # Sodium citrate
    '3116009': 'citrate',    # Blood coagulation panel
    '119266004': 'citrate',  # Coagulation
    '440685005': 'citrate',  # Calculation of international normalised ratio
    # Fluoride oxalate
    '271062006': 'fluoride',  # Fasting blood glucose measurement
    '33747003': 'fluoride',   # Glucose measurement, blood
    # Urine
    '401324008': 'urine',    # Urine microscopy, culture and sensitivities
    '167271000': 'urine',    # Urine protein test
    # Swab
    '269946004': 'swab',     # Throat swab taken
}

# Display-text hints, in order: (pattern, preset, word shown as the reason).
NAME_HINTS = [
    (re.compile(r'\bserum\b', re.I), 'sst', 'serum'),
    (re.compile(r'\burine\b|\burinary\b', re.I), 'urine', 'urine'),
    (re.compile(r'\bswab\b', re.I), 'swab', 'swab'),
    (re.compile(r'\bedta\b', re.I), 'edta', 'EDTA'),
    (re.compile(r'\bcoagulation\b|\binr\b|\baptt\b|\bprothrombin\b', re.I), 'citrate', 'coagulation'),
    (re.compile(r'\bfasting (blood )?glucose\b|\bglucose tolerance\b', re.I), 'fluoride', 'glucose'),
]

# SNOMED specimens too general to pick a tube from.
_GENERIC_SPECIMENS = {'123038009', '119297000'}  # Specimen, Blood specimen


@lru_cache(maxsize=512)
def snomed_specimen_ancestors(code):
    """The test's SNOMED 'has specimen' targets and all their ancestors, as (code, display) pairs."""
    resp = requests.get(f'{ONTOSERVER}/ValueSet/$expand', timeout=8, params={
        'url': f'{SCT}?fhir_vs=ecl/>> ({code} . {HAS_SPECIMEN})', 'count': 200})
    resp.raise_for_status()
    return tuple((c['code'], c.get('display', '')) for c in resp.json().get('expansion', {}).get('contains', []))


def _snomed_preset(code, ancestors_of):
    try:
        ancestors = dict(ancestors_of(code))
    except (requests.RequestException, ValueError, KeyError) as e:
        logging.warning(f'SNOMED has-specimen lookup failed for {code}: {e}')
        return None, None
    matches = {p['type']['code'] for p in PRESETS if p['type'] and p['type']['code'] in ancestors
               and p['type']['code'] not in _GENERIC_SPECIMENS}
    candidates = [p for p in PRESETS if p['type'] and p['type']['code'] in matches]
    if len(candidates) == 1:
        preset = candidates[0]
        return preset['key'], f"SNOMED: {ancestors[preset['type']['code']] or preset['type']['display']}"
    return None, None


def suggest_preset(code, display, ancestors_of=None):
    """(preset key, reason) for a test: the usual tube, then SNOMED has-specimen, then a name hint;
    (None, None) when nothing points to one tube."""
    code, display = (code or '').strip(), (display or '').strip()
    if code in USUAL_TUBE:
        return USUAL_TUBE[code], 'usual tube'
    if code:
        preset, reason = _snomed_preset(code, ancestors_of or snomed_specimen_ancestors)
        if preset:
            return preset, reason
    for pattern, preset, word in NAME_HINTS:
        if pattern.search(display):
            return preset, f'name: {word}'
    return None, None


def _coding(system, code, display):
    coding = {'system': system, 'display': display}
    if code:
        coding['code'] = code
    return {'coding': [coding], 'text': display}


def fhir_collected_time(value, now):
    """A datetime-local form value as a Brisbane (UTC+10) FHIR dateTime; `now` when blank or invalid."""
    if not value:
        return now
    try:
        return datetime.datetime.fromisoformat(value).strftime('%Y-%m-%dT%H:%M:%S.%f+10:00')
    except ValueError:
        return now


def specimen_resource(tube, specimen_id, subject, identifier_value, collected_now):
    """A collected (status available) Specimen for one tube from the form."""
    preset = PRESET_BY_KEY.get(tube.get('preset')) or PRESET_BY_KEY['other']
    type_code = (tube.get('typeCode') or '').strip()
    type_display = (tube.get('typeDisplay') or '').strip()
    if preset['type'] and not type_display:
        type_code, type_display = preset['type']['code'], preset['type']['display']
    resource = {
        'resourceType': 'Specimen',
        'meta': {'profile': ['http://hl7.org.au/fhir/StructureDefinition/au-specimen']},
        'id': specimen_id,
        'identifier': [{'use': 'usual', 'system': 'http://myclinic.example.org.au/specimen-identifier',
                        'value': identifier_value}],
        'status': 'available',
        'subject': subject,
    }
    if type_display:
        resource['type'] = _coding(SCT, type_code, type_display)
    if preset.get('container'):
        container = {'type': _coding(SCT, preset['container']['code'], preset['container']['display'])}
        if preset.get('additive'):
            container['additiveCodeableConcept'] = _coding(
                V2_ADDITIVE, preset['additive']['code'], preset['additive']['display'])
        resource['container'] = [container]
    collection = {'collectedDateTime': fhir_collected_time((tube.get('collected') or '').strip(), collected_now)}
    if (tube.get('methodDisplay') or '').strip():
        collection['method'] = _coding(SCT, (tube.get('methodCode') or '').strip(), tube['methodDisplay'].strip())
    if (tube.get('siteDisplay') or '').strip():
        collection['bodySite'] = _coding(SCT, (tube.get('siteCode') or '').strip(), tube['siteDisplay'].strip())
    resource['collection'] = collection
    return resource


def tube_label(tube):
    """Short label for a tube, e.g. 'EDTA (lavender)', or the chosen type for Other."""
    preset = PRESET_BY_KEY.get(tube.get('preset'))
    if preset and preset['key'] != 'other':
        return preset['label']
    return (tube.get('typeDisplay') or 'Specimen').strip()
