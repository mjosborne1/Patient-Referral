// Named FHIR connection profiles (openspec/changes/add-fhir-connection-profiles).
//
// Profiles live in localStorage.fhirProfiles; activeFhirProfile names the active one. Activating
// a profile copies it into the keys every page already reads to build its X-FHIR-* headers, so
// no page's request code needs to know about profiles.
(function () {
    const PROFILES_KEY = 'fhirProfiles';
    const ACTIVE_KEY = 'activeFhirProfile';
    // profile field -> the active localStorage key pages read
    const ACTIVE_KEYS = {
        url: 'fhir_server_url',
        authMode: 'fhirAuthMode',
        username: 'fhirUsername',
        password: 'fhirPassword',
        smartClientId: 'smart_client_id',
        smartScopes: 'smart_scopes',
        smartAuthUrl: 'smart_auth_url',
        smartTokenUrl: 'smart_token_url',
    };

    function list() {
        try {
            const profiles = JSON.parse(localStorage.getItem(PROFILES_KEY) || '[]');
            return Array.isArray(profiles) ? profiles : [];
        } catch (e) {
            return [];
        }
    }

    function store(profiles) {
        localStorage.setItem(PROFILES_KEY, JSON.stringify(profiles));
    }

    function activeName() {
        return localStorage.getItem(ACTIVE_KEY) || '';
    }

    function find(name) {
        return list().find(p => p.name === name) || null;
    }

    // The connection the active keys hold now (as the pre-profile settings modal left them).
    function fromActiveKeys() {
        const legacyAuth = localStorage.getItem('useFhirAuth') === 'true' ? 'basic' : 'none';
        return {
            url: localStorage.getItem('fhir_server_url') || localStorage.getItem('fhirServerUrl') || '',
            authMode: localStorage.getItem('fhirAuthMode') || legacyAuth,
            username: localStorage.getItem('fhirUsername') || '',
            password: localStorage.getItem('fhirPassword') || '',
            smartClientId: localStorage.getItem('smart_client_id') || '',
            smartScopes: localStorage.getItem('smart_scopes') || '',
            smartAuthUrl: localStorage.getItem('smart_auth_url') || '',
            smartTokenUrl: localStorage.getItem('smart_token_url') || '',
        };
    }

    // First load with profiles: turn an existing single connection into one active profile.
    function migrate() {
        if (localStorage.getItem(PROFILES_KEY) !== null) return;
        const current = fromActiveKeys();
        if (current.url || current.username) {
            const profile = {name: current.username || 'Default', ...current, url: current.url.trim()};
            store([profile]);
            localStorage.setItem(ACTIVE_KEY, profile.name);
            apply(profile);
        } else {
            store([]);
        }
        localStorage.removeItem('fhirServerUrl');
    }

    // Write a profile into the active keys (or clear them when profile is null).
    function apply(profile) {
        Object.entries(ACTIVE_KEYS).forEach(([field, key]) => {
            let value = profile ? (profile[field] || '') : '';
            if (field === 'url') value = value.trim();  // a pasted URL often carries a trailing space
            // Basic credentials only travel with a basic-auth profile.
            const unused = profile && (field === 'username' || field === 'password') && profile.authMode !== 'basic';
            if (value && !unused) localStorage.setItem(key, value);
            else localStorage.removeItem(key);
        });
        localStorage.removeItem('useFhirAuth');
        localStorage.removeItem('fhirServerUrl');
    }

    // Drop any SMART token so it is never sent in another context.
    function clearSmartToken() {
        localStorage.removeItem('smart_access_token');
        localStorage.removeItem('smart_patient_id');
        return fetch('/smart/logout', {method: 'POST'}).catch(() => {});
    }

    // Switch context: make the named profile active, clear SMART tokens, reload.
    async function activate(name) {
        const profile = find(name);
        if (!profile) return;
        localStorage.setItem(ACTIVE_KEY, profile.name);
        apply(profile);
        await clearSmartToken();
        location.reload();
    }

    // Insert or replace a profile. originalName is its name before this edit ('' for a new one).
    // Returns an error message, or '' on success.
    function save(profile, originalName) {
        const name = (profile.name || '').trim();
        if (!name) return 'Give the profile a name.';
        const profiles = list();
        if (profiles.some(p => p.name === name && p.name !== originalName)) {
            return `A profile named "${name}" already exists.`;
        }
        const saved = {...profile, name};
        const index = profiles.findIndex(p => p.name === originalName);
        if (index >= 0) profiles[index] = saved; else profiles.push(saved);
        store(profiles);
        // Editing the active profile keeps the active keys (and its name) in step.
        if (originalName && originalName === activeName()) {
            localStorage.setItem(ACTIVE_KEY, name);
            apply(saved);
        }
        return '';
    }

    // Remove a profile. Deleting the active one activates the first remaining profile, or
    // clears the active keys (app defaults) when none remain. Returns true if the active changed.
    function remove(name) {
        const profiles = list().filter(p => p.name !== name);
        store(profiles);
        if (name !== activeName()) return false;
        const next = profiles[0] || null;
        if (next) localStorage.setItem(ACTIVE_KEY, next.name);
        else localStorage.removeItem(ACTIVE_KEY);
        apply(next);
        clearSmartToken();
        return true;
    }

    function uniqueName(base) {
        const names = new Set(list().map(p => p.name));
        if (!names.has(base)) return base;
        for (let i = 2; ; i++) {
            if (!names.has(`${base} ${i}`)) return `${base} ${i}`;
        }
    }

    // Sidebar dropdown: list profiles, select the active one, switch on change.
    function renderSelect(select) {
        const profiles = list();
        const active = activeName();
        select.innerHTML = '';
        if (profiles.length === 0) {
            select.add(new Option('Default', ''));
            select.disabled = true;
        } else {
            profiles.forEach(p => select.add(new Option(p.name, p.name, false, p.name === active)));
            select.disabled = false;
        }
        const label = profiles.length ? (active || profiles[0].name) : 'Default';
        const row = select.closest('[data-fhir-profile-row]');
        if (row) row.title = `FHIR connection: ${label}`;
    }

    function initSidebar() {
        const select = document.getElementById('fhirProfileSelect');
        if (!select) return;
        renderSelect(select);
        select.addEventListener('change', () => activate(select.value));
    }

    // The X-FHIR-* headers for the active connection, merged over `extra` (e.g. Content-Type).
    // The server reads these to pick the FHIR server and credentials (fhirutils.py).
    function fhirHeaders(extra) {
        const headers = {...(extra || {})};
        const url = (localStorage.getItem('fhir_server_url') || '').trim();
        if (url) headers['X-FHIR-Server-URL'] = url;
        const authMode = localStorage.getItem('fhirAuthMode') ||
            (localStorage.getItem('useFhirAuth') === 'true' ? 'basic' : 'none');
        if (authMode === 'basic') {
            const username = localStorage.getItem('fhirUsername');
            const password = localStorage.getItem('fhirPassword');
            if (username && password) {
                headers['X-FHIR-Username'] = username;
                headers['X-FHIR-Password'] = password;
            }
        } else if (authMode === 'smart') {
            const token = localStorage.getItem('smart_access_token');
            if (token) headers['X-FHIR-Bearer-Token'] = token;
        }
        return headers;
    }

    migrate();
    window.fhirHeaders = fhirHeaders;
    // Every htmx request carries the active connection's headers.
    document.addEventListener('htmx:configRequest', evt => Object.assign(evt.detail.headers, fhirHeaders()));
    window.FhirProfiles = {list, find, activeName, apply, activate, save, remove, uniqueName,
                           fromActiveKeys, clearSmartToken, renderSelect};
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initSidebar);
    else initSidebar();
})();
