import base64
import os
import logging
import requests
import urllib3
from datetime import datetime
from dotenv import load_dotenv
from typing import Optional, Tuple, Union
from flask import request, session

# Internal sentinel: distinguishes "caller didn't pass auth" (use env fallback)
# from "caller explicitly passed None" (force unauthenticated request).
_UNSET = object()

def fhir_get(path, fhir_server_url=None, auth_credentials=_UNSET, bearer_token=None, **kwargs):
    """
    Wrapper for requests.get that includes FHIR server auth.
    path: the endpoint path, e.g. '/Patient?_count=10'
    fhir_server_url: full base URL, e.g. 'https://smile.sparked-fhir.com/aucore/fhir/DEFAULT'
    auth_credentials:
      - omitted / _UNSET  → fall back to FHIR_USERNAME/FHIR_PASSWORD env vars
      - tuple (user, pass) → use these credentials
      - None              → explicitly unauthenticated, skip env-var fallback
    bearer_token: if provided, use Bearer token auth instead of Basic auth
    """
    # Read at call time so load_dotenv() in app.py has already run.
    # Set FHIR_VERIFY_SSL=false in .env for servers with untrusted certificates.
    verify_ssl = os.environ.get('FHIR_VERIFY_SSL', 'true').lower() not in ('false', '0', 'no')
    if not verify_ssl:
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

    base_url = fhir_server_url or os.environ.get('FHIR_SERVER_URL')
    url = ''
    if base_url:
        url = base_url.rstrip('/') + '/' + path.lstrip('/')

    # Bearer token takes priority over Basic auth
    if bearer_token:
        headers = kwargs.pop('headers', {})
        headers['Authorization'] = f'Bearer {bearer_token}'
        print(f'Attempting get {url} using Bearer token')
        return requests.get(url, headers=headers, verify=verify_ssl, **kwargs)

    if auth_credentials is _UNSET:
        # Caller didn't specify — fall back to environment
        env_user = os.environ.get('FHIR_USERNAME')
        env_pass = os.environ.get('FHIR_PASSWORD')
        auth: Optional[Tuple[str, str]] = (env_user, env_pass) if env_user and env_pass else None
    else:
        # None → unauthenticated; tuple → use it
        auth = auth_credentials  # type: ignore[assignment]

    if auth:
        print(f'Attempting get {url} using auth {auth[0]}:*****')  # Hide password in logs
        return requests.get(url, auth=auth, verify=verify_ssl, **kwargs)
    else:
        print(f'Attempting get {url} with no auth')
        return requests.get(url, verify=verify_ssl, **kwargs)

def format_fhir_date(date_str, fmt="D"):
    """
    Takes a FHIR date or datetime string and returns a formatted date.
    - fmt="D": returns 'YYYY-MM-DD'
    - fmt="DT": returns 'YYYY-MM-DD HH:MM'
    Handles both 'YYYY-MM-DD' and 'YYYY-MM-DDTHH:MM:SS' formats.
    Returns the original string if parsing fails or input is empty.
    """
    if not date_str:
        return ''
    try:
        if 'T' in date_str:
            dt = datetime.strptime(date_str[:19], '%Y-%m-%dT%H:%M:%S')
            if fmt == "DT":
                return dt.strftime('%Y-%m-%d %H:%M')
            else:
                return dt.strftime('%Y-%m-%d')
        else:
            dt = datetime.strptime(date_str, '%Y-%m-%d')
            return dt.strftime('%Y-%m-%d')
    except ValueError:
        return date_str
    
def get_text_display(codeable_concept, default="Unknown"):
    """
    Returns the best display string for a FHIR CodeableConcept.
    - Prefers the first coding.display, then text, else default.
    """
    if not codeable_concept:
        return default
    # Try coding.display
    codings = codeable_concept.get('coding', [])
    for coding in codings:
        if coding.get('display'):
            return coding['display']
    # Try text
    if codeable_concept.get('text'):
        return codeable_concept['text']
    return default

def find_category(categories, system, code):
    """
    Returns True if any coding in any category matches the given system and code.
    categories: list of category dicts (each with 'coding' list)
    system: string, e.g. "http://terminology.hl7.org/CodeSystem/observation-category"
    code: string, e.g. "laboratory"
    """
    if not categories:
        return False
    for cat in categories:
        for coding in cat.get('coding', []):
            if coding.get('system') == system and coding.get('code') == code:
                return True
    return False


def get_form_data(request):
    """
    Utility function to process and log form data from a Flask request.
    Handles both single and multi-valued form fields.
    
    Args:
        request: The Flask request object
        
    Returns:
        dict: Processed form data with single values unwrapped
    """
    form_data = {}
    for key in request.form:
        values = request.form.getlist(key)
        form_data[key] = values if len(values) > 1 else values[0]
    
    return form_data


# ── Per-request FHIR server URL and credentials ──────────────────────────────

def _same_server(a, b):
    return (a or '').strip().rstrip('/') == (b or '').strip().rstrip('/')


def get_fhir_bearer_token():
    """The SMART bearer token for this request: the browser's X-FHIR-Bearer-Token header, else the
    token a SMART launch left in the Flask session, but only when the browser has not said how to
    authenticate otherwise. Basic credentials win, and a session token is never sent to a server
    other than the one it was issued for (a leftover token otherwise overrides the active profile)."""
    token = request.headers.get('X-FHIR-Bearer-Token')
    if token:
        return token
    if request.headers.get('X-FHIR-Username'):
        return None
    browser_url = request.headers.get('X-FHIR-Server-URL')
    if browser_url and not _same_server(browser_url, session.get('smart_fhir_url')):
        return None
    return session.get('smart_access_token')

def get_fhir_server_url():
    # Try to get from custom header (set by frontend from localStorage), fallback to default
    # Strip whitespace: a URL pasted into Settings with a trailing space otherwise builds
    # "…/fhir /Patient", which the server answers with an error.
    url = (request.headers.get('X-FHIR-Server-URL') or '').strip()
    if not url:
        url = os.environ.get('FHIR_SERVER_URL', 'https://aucore.aidbox.beda.software/fhir').strip()
    return url


def _credentials_sent(response):
    """How the failed request authenticated, for the message: the basic username (never the
    password), a bearer token, or nothing."""
    request_sent = getattr(response, 'request', None)
    if request_sent is None:
        return ''
    authorization = request_sent.headers.get('Authorization', '')
    if authorization.startswith('Basic '):
        try:
            username = base64.b64decode(authorization[6:]).decode('utf-8').split(':', 1)[0]
        except (ValueError, UnicodeDecodeError):
            username = '?'
        return f"sent as basic user {username}"
    if authorization.startswith('Bearer '):
        return "sent with a SMART bearer token"
    return "sent without credentials"


def fhir_failure_message(response=None, error=None):
    """A readable reason a FHIR request failed: the HTTP status, the OperationOutcome diagnostics
    (or the start of the body), and a hint for the usual causes. Pass the failed response, or the
    requests exception when the server could not be reached."""
    if error is not None:
        return (f"Could not reach the FHIR server ({type(error).__name__}: {error}). "
                "Check the server URL in Settings and that this machine can reach it.")
    status = f"{response.status_code} {response.reason or ''}".strip()
    detail = ''
    try:
        body = response.json()
        if body.get('resourceType') == 'OperationOutcome':
            detail = '; '.join(i.get('diagnostics') or i.get('details', {}).get('text', '')
                               for i in body.get('issue', []) if i.get('diagnostics') or i.get('details'))
    except ValueError:
        # An HTML error page (e.g. a proxy's login page) says nothing useful in one line.
        if 'html' not in response.headers.get('Content-Type', '').lower():
            detail = (response.text or '').strip()[:200]
    message = f"The FHIR server returned {status} for {response.request.method if response.request else 'GET'} {response.url}"
    sent = _credentials_sent(response)
    if sent:
        message += f" ({sent})"
    if detail:
        message += f": {detail}"
    if response.status_code in (401, 403):
        message += ". Check the username and password (or token) in Settings."
    elif response.status_code in (400, 404, 405):
        message += ". Check the server URL in Settings: it should be the FHIR base, ending before the resource type (e.g. …/fhir)."
    return message

def get_fhir_auth_credentials():
    """Returns (username, password) tuple, or None for unauthenticated requests.
    Never falls back to .env credentials when the frontend has specified a custom server URL,
    to avoid leaking credentials to a different server.
    """
    # 1. Per-request credentials sent by the frontend from Settings
    username = request.headers.get('X-FHIR-Username')
    password = request.headers.get('X-FHIR-Password')
    if username and password:
        logging.debug(f"Auth check - using header credentials for user: {username}")
        return (username, password)

    # 2. Frontend specified a custom server but no auth headers → that server
    #    needs no authentication; do NOT fall back to .env credentials which belong
    #    to a different server.
    if request.headers.get('X-FHIR-Server-URL'):
        logging.debug("Auth check - custom server URL present but no auth headers; unauthenticated")
        return None

    # 3. No frontend override at all. Only use .env credentials when FHIR_SERVER_URL
    #    is also in .env (they were configured together for the same server).
    if not os.environ.get('FHIR_SERVER_URL'):
        logging.debug("Auth check - no FHIR_SERVER_URL in env; omitting env credentials")
        return None

    env_username = os.environ.get('FHIR_USERNAME')
    env_password = os.environ.get('FHIR_PASSWORD')
    logging.debug(f"Auth check - falling back to env credentials, username: {env_username}")
    if env_username and env_password:
        return (env_username, env_password)
    return None
