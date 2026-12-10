// Specimen per request (openspec/changes/add-specimen-per-request).
//
// With Pathology and "Specimen collected?" ticked, the order form lists the tubes collected here
// (window state below) and tags each selected test with one of them, or with none (collected at
// the collection centre). Tags start as suggestions from /api/specimens/suggest and must be
// confirmed before the form can be submitted. Tubes post as the hidden `specimens` field; each
// test's tag travels in selectedTests[i].specimen.
//
// The order form is an htmx partial that may be swapped in more than once: state and listeners
// are set up once, and every DOM lookup happens at call time.
(function () {
    if (window.SpecimenTagging) return;

    const NO_SPECIMEN = '';
    const state = {
        presets: [],
        presetByKey: {},
        specimens: [],       // [{key, preset, typeCode, typeDisplay, methodCode, methodDisplay, siteCode, siteDisplay, collected}]
        activeKey: null,     // the specimen open in the editor
        seq: 0,
        suggestions: {},     // "code|display" -> {preset, reason}
        presetsLoading: null,
    };

    const el = id => document.getElementById(id);
    const esc = text => String(text ?? '').replace(/[&<>"']/g, c => (
        {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
    const testKey = t => `${t.code || ''}|${t.display || t.text || ''}`;
    const tests = () => (window.selectedTests || []).filter(t => t && typeof t === 'object');
    const specimenByKey = key => state.specimens.find(s => s.key === key) || null;

    function enabled() {
        const pathology = el('pathologyRequest');
        const collected = el('specimenCollected');
        return !!(pathology && pathology.checked && collected && collected.checked);
    }

    function nowLocal() {
        const d = new Date();
        const pad = n => String(n).padStart(2, '0');
        return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
    }

    function loadPresets() {
        if (state.presets.length) return Promise.resolve();
        if (!state.presetsLoading) {
            state.presetsLoading = fetch('/api/specimens/presets')
                .then(r => r.json())
                .then(presets => {
                    state.presets = presets;
                    presets.forEach(p => { state.presetByKey[p.key] = p; });
                })
                .catch(() => { state.presetsLoading = null; });
        }
        return state.presetsLoading;
    }

    // Suggestions for tests not asked about yet (one call per batch, cached per test).
    async function loadSuggestions() {
        const missing = tests().filter(t => !(testKey(t) in state.suggestions));
        if (!missing.length) return;
        try {
            const resp = await fetch('/api/specimens/suggest', {
                method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({tests: missing.map(t => ({code: t.code || '', display: t.display || t.text || ''}))}),
            });
            const body = await resp.json();
            missing.forEach((t, i) => { state.suggestions[testKey(t)] = body.suggestions[i] || {preset: null, reason: null}; });
        } catch (e) {
            missing.forEach(t => { state.suggestions[testKey(t)] = {preset: null, reason: null}; });
        }
    }

    function presetLabel(key) {
        return (state.presetByKey[key] || {}).label || key;
    }

    function specimenLabel(s) {
        if (s.preset === 'other') return s.typeDisplay || 'Other specimen';
        return presetLabel(s.preset);
    }

    // Re-suggest every unconfirmed tag, and any confirmed tag whose tube was removed.
    function applySuggestions() {
        tests().forEach(t => {
            const lost = t.specimen && !specimenByKey(t.specimen);
            if (t.specimenState === 'confirmed' && !lost) return;
            const suggestion = state.suggestions[testKey(t)] || {};
            const tube = suggestion.preset ? state.specimens.find(s => s.preset === suggestion.preset) : null;
            t.specimen = tube ? tube.key : NO_SPECIMEN;
            t.specimenState = 'suggested';
        });
    }

    function addSpecimen(presetKey) {
        const previous = state.specimens[state.specimens.length - 1] || {};
        const specimen = {
            key: `S${++state.seq}`, preset: presetKey, typeCode: '', typeDisplay: '',
            // Tubes from one draw share the collection details.
            methodCode: previous.methodCode || '', methodDisplay: previous.methodDisplay || '',
            siteCode: previous.siteCode || '', siteDisplay: previous.siteDisplay || '',
            collected: previous.collected || nowLocal(),
        };
        state.specimens.push(specimen);
        if (presetKey === 'other' || state.specimens.length === 1) state.activeKey = specimen.key;
        applySuggestions();
        render();
        return specimen;
    }

    function removeSpecimen(key) {
        state.specimens = state.specimens.filter(s => s.key !== key);
        if (state.activeKey === key) state.activeKey = null;
        applySuggestions();
        render();
    }

    function setTag(index, key) {
        const t = tests()[index];
        if (!t) return;
        t.specimen = key;
        t.specimenState = 'confirmed';
        render();
    }

    function confirmTag(index) {
        const t = tests()[index];
        if (t) { t.specimenState = 'confirmed'; render(); }
    }

    function acceptAll() {
        tests().forEach(t => { t.specimenState = 'confirmed'; });
        render();
    }

    // ── Rendering ────────────────────────────────────────────────────────────
    function renderPresetMenu() {
        const menu = el('specimenPresetMenu');
        if (!menu) return;
        menu.innerHTML = state.presets.map(p => `
            <li><button type="button" class="dropdown-item" data-spec-action="add" data-preset="${esc(p.key)}">
                <span class="d-inline-block rounded-circle me-2 border" style="width:.8em;height:.8em;background:${esc(p.colour)}"></span>${esc(p.label)}
            </button></li>`).join('');
    }

    function formatCollected(value) {
        if (!value) return '';
        const d = new Date(value);
        return isNaN(d) ? value : d.toLocaleString([], {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'});
    }

    function renderSpecimenList() {
        const list = el('specimenList');
        if (!list) return;
        if (!state.specimens.length) {
            list.innerHTML = '<div class="text-muted small">No tubes yet. Use <strong>Add specimen</strong> for each tube collected here.</div>';
            return;
        }
        list.innerHTML = state.specimens.map(s => {
            const preset = state.presetByKey[s.preset] || {};
            const type = s.typeDisplay || (preset.type || {}).display || '';
            const details = [type, s.methodDisplay, s.siteDisplay, formatCollected(s.collected)].filter(Boolean).map(esc).join(' · ');
            const active = s.key === state.activeKey ? ' border-primary' : '';
            return `<div class="d-flex align-items-center border rounded px-2 py-1 mb-1 small${active}">
                <span class="d-inline-block rounded me-2 border" style="width:.7em;height:1.4em;background:${esc(preset.colour || '#adb5bd')}"></span>
                <strong class="me-2">${esc(s.key)}</strong>
                <span class="me-2">${esc(specimenLabel(s))}</span>
                <span class="text-muted text-truncate">${details}</span>
                <span class="ms-auto text-nowrap">
                    <button type="button" class="btn btn-sm btn-link p-0 me-2" data-spec-action="edit" data-key="${esc(s.key)}" title="Edit ${esc(s.key)}"><i class="fas fa-pen"></i></button>
                    <button type="button" class="btn btn-sm btn-link p-0 text-danger" data-spec-action="remove" data-key="${esc(s.key)}" title="Remove ${esc(s.key)}"><i class="fas fa-trash"></i></button>
                </span>
            </div>`;
        }).join('');
    }

    // The existing specimen fields edit whichever tube is active.
    function renderEditor() {
        const wrap = el('specimenEditorWrap');
        if (!wrap) return;
        const s = specimenByKey(state.activeKey);
        wrap.classList.toggle('d-none', !s);
        if (!s) return;
        const preset = state.presetByKey[s.preset] || {};
        el('specimenEditorTitle').textContent = `Editing ${s.key} · ${specimenLabel(s)}`;
        el('specimenType').value = s.typeDisplay || (preset.type || {}).display || '';
        el('specimenTypeCode').value = s.typeCode || (preset.type || {}).code || '';
        el('collectionMethod').value = s.methodDisplay;
        el('collectionMethodCode').value = s.methodCode;
        el('bodySite').value = s.siteDisplay;
        el('bodySiteCode').value = s.siteCode;
        el('collectionDateTime').value = s.collected;
    }

    // Read the editor back into the active tube (after captureSpecimenCode has set the code fields).
    function syncEditor() {
        const s = specimenByKey(state.activeKey);
        if (!s) return;
        if (typeof captureSpecimenCode === 'function') {
            captureSpecimenCode('specimenType', 'specimenTypeCode', 'specimenTypeDisplay');
            captureSpecimenCode('collectionMethod', 'collectionMethodCode', 'collectionMethodDisplay');
            captureSpecimenCode('bodySite', 'bodySiteCode', 'bodySiteDisplay');
        }
        const preset = state.presetByKey[s.preset] || {};
        const typeDisplay = el('specimenType').value.trim();
        // A preset keeps its own type unless the user picks a different one.
        if (preset.type && typeDisplay === preset.type.display) {
            s.typeDisplay = ''; s.typeCode = '';
        } else {
            s.typeDisplay = typeDisplay; s.typeCode = el('specimenTypeCode').value.trim();
        }
        s.methodDisplay = el('collectionMethod').value.trim();
        s.methodCode = el('collectionMethodCode').value.trim();
        s.siteDisplay = el('bodySite').value.trim();
        s.siteCode = el('bodySiteCode').value.trim();
        s.collected = el('collectionDateTime').value;
        renderSpecimenList();
        renderTests();
        syncHidden();
    }

    function tagCell(t, index) {
        const options = state.specimens.map(s =>
            `<option value="${esc(s.key)}"${t.specimen === s.key ? ' selected' : ''}>${esc(s.key)} · ${esc(specimenLabel(s))}</option>`).join('');
        const select = `<select class="form-select form-select-sm" data-spec-test="${index}" aria-label="Specimen for ${esc(t.display || t.text)}">
            ${options}<option value=""${!t.specimen ? ' selected' : ''}>— no specimen (collection centre)</option></select>`;
        if (t.specimenState === 'confirmed') {
            return `${select}<div class="small text-success mt-1"><i class="fas fa-check"></i> confirmed</div>`;
        }
        const suggestion = state.suggestions[testKey(t)] || {};
        const missingTube = suggestion.preset && !t.specimen;
        const why = missingTube ? 'tube not on form' : suggestion.reason;
        const reason = why ? ` · ${esc(why)}` : '';
        const add = missingTube
            ? ` <button type="button" class="btn btn-sm btn-outline-secondary py-0 ms-1" data-spec-action="add-for" data-preset="${esc(suggestion.preset)}" data-index="${index}">+ Add ${esc(presetLabel(suggestion.preset))}</button>`
            : '';
        return `${select}<div class="small mt-1">
            <span class="badge bg-warning text-dark">suggested${reason}</span>${add}
            <button type="button" class="btn btn-sm btn-outline-success py-0 ms-1" data-spec-action="confirm" data-index="${index}" title="Confirm">✓</button>
        </div>`;
    }

    function renderTests() {
        const display = el('selectedTestsDisplay');
        if (!display || !enabled() || !tests().length) return;
        const pending = tests().filter(t => t.specimenState !== 'confirmed').length;
        display.innerHTML = `
            <div class="d-flex align-items-center mb-1">
                <small class="text-muted"><strong>Selected Tests (${tests().length})</strong></small>
                ${pending ? `<button type="button" class="btn btn-sm btn-outline-success ms-auto py-0" data-spec-action="accept-all">Accept all suggestions (${pending})</button>` : ''}
            </div>
            <table class="table table-sm align-middle mb-1">
                <thead><tr><th>#</th><th>Test</th><th style="width: 48%">Specimen</th><th></th></tr></thead>
                <tbody>${tests().map((t, i) => `
                    <tr>
                        <td>${i + 1}</td>
                        <td>${esc(t.text || t.display)}${t.code ? ` <small class="text-muted">(${esc(t.code)})</small>` : ''}</td>
                        <td>${tagCell(t, i)}</td>
                        <td><button type="button" class="btn-close btn-sm" aria-label="Remove test" onclick="removeTest(${i})"></button></td>
                    </tr>`).join('')}
                </tbody>
            </table>
            <div id="specimenGuard" class="small text-danger d-none"></div>`;
    }

    function syncHidden() {
        const specimensField = el('specimensJson');
        if (specimensField) specimensField.value = JSON.stringify(enabled() ? state.specimens : []);
        const testsField = el('selectedTests');
        if (testsField) testsField.value = JSON.stringify(window.selectedTests || []);
    }

    function render() {
        renderSpecimenList();
        renderEditor();
        renderTests();
        syncHidden();
    }

    // Called after the test list or the pathway toggles change.
    async function refresh() {
        syncHidden();
        if (!enabled()) return;
        await loadPresets();
        renderPresetMenu();
        await loadSuggestions();
        applySuggestions();
        render();
    }

    function reset() {
        state.specimens = [];
        state.activeKey = null;
        state.seq = 0;
        render();
    }

    // Why the form cannot be submitted yet, or ''.
    function blockingReason() {
        if (!enabled()) return '';
        const unconfirmed = tests().filter(t => t.specimenState !== 'confirmed');
        if (unconfirmed.length) {
            return `Confirm the specimen for ${unconfirmed.length} test${unconfirmed.length > 1 ? 's' : ''} (✓ or Accept all suggestions).`;
        }
        const untyped = state.specimens.filter(s => s.preset === 'other' && !s.typeDisplay);
        if (untyped.length) return `Choose a specimen type for ${untyped.map(s => s.key).join(', ')}.`;
        return '';
    }

    // ── Events (delegated once) ──────────────────────────────────────────────
    document.addEventListener('click', event => {
        const button = event.target.closest('[data-spec-action]');
        if (!button) return;
        const action = button.dataset.specAction;
        if (action === 'add') addSpecimen(button.dataset.preset);
        else if (action === 'add-for') {
            const tube = addSpecimen(button.dataset.preset);
            const t = tests()[Number(button.dataset.index)];
            if (t) { t.specimen = tube.key; t.specimenState = 'suggested'; render(); }
        } else if (action === 'remove') removeSpecimen(button.dataset.key);
        else if (action === 'edit') { state.activeKey = button.dataset.key; render(); }
        else if (action === 'close-editor') { syncEditor(); state.activeKey = null; render(); }
        else if (action === 'confirm') confirmTag(Number(button.dataset.index));
        else if (action === 'accept-all') acceptAll();
    });

    document.addEventListener('change', event => {
        const select = event.target.closest('select[data-spec-test]');
        if (select) { setTag(Number(select.dataset.specTest), select.value); return; }
        if (['specimenType', 'collectionMethod', 'bodySite', 'collectionDateTime'].includes(event.target.id)) syncEditor();
    });
    document.addEventListener('focusout', event => {
        if (['specimenType', 'collectionMethod', 'bodySite'].includes(event.target.id)) syncEditor();
    });

    // Block submitting while a specimen tag is unconfirmed.
    document.addEventListener('htmx:beforeRequest', event => {
        if (!event.target || event.target.id !== 'diagnosticRequestForm') return;
        syncEditor();
        const reason = blockingReason();
        if (!reason) { syncHidden(); return; }
        event.preventDefault();
        const guard = el('specimenGuard');
        if (guard) { guard.textContent = reason; guard.classList.remove('d-none'); guard.scrollIntoView({block: 'center'}); }
        else alert(reason);
    });

    window.SpecimenTagging = {refresh, reset, addSpecimen, removeSpecimen, acceptAll, blockingReason, state};
})();
