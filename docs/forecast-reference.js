/* Read-only forecast references for the WAWP shift review. */
(function(root){
'use strict';

const HOUR = 3600000;
const DAY = 24 * HOUR;
const LOCATION = '74.01.18.2002';
const BMKG_API = `https://api.bmkg.go.id/publik/prakiraan-cuaca?adm4=${LOCATION}`;
const BMKG_PAGE = `https://www.bmkg.go.id/cuaca/prakiraan-cuaca/${LOCATION}`;
const TAF_PAGE = 'https://web-aviation.bmkg.go.id/web/taf.php';
const AVIATION_SOURCE = 'BMKG Aviation API';
const AVIATION_CACHE = 300000;

function utc(text) {
    if (typeof text !== 'string') return NaN;
    const match = /^(\d{4}-\d\d-\d\d)[T ](\d\d:\d\d:\d\d)(?:Z|\+00:00)?$/.exec(text);
    if (!match) return NaN;
    const normalized = `${match[1]}T${match[2]}Z`;
    const epoch = Date.parse(normalized);
    return Number.isFinite(epoch) && new Date(epoch).toISOString().replace('.000', '') === normalized ? epoch : NaN;
}

function calendarHours(reference, day, hour) {
    const date = new Date(reference);
    const y = date.getUTCFullYear();
    const m = date.getUTCMonth();
    if (day < 1 || day > 31 || hour > 24) return [];
    return [-1, 0, 1].flatMap(offset => {
        const monthStart = new Date(Date.UTC(y, m + offset, 1));
        const start = new Date(Date.UTC(y, m + offset, day));
        return start.getUTCMonth() === monthStart.getUTCMonth() ? [+start + hour * HOUR] : [];
    });
}

function parseTaf(raw, issueDate, source) {
    raw = String(raw || '').trim();
    source = String(source || '').trim();
    if (!raw || raw.length > 4000 || !source || source.length > 160 || !/^\d{4}-\d\d-\d\d$/.test(issueDate)) {
        throw new Error('Enter the WAWP message, full UTC issue date and source reference.');
    }
    const normalized = raw.replace(/\|/g, ' ').replace(/\s+/g, ' ').trim();
    const tokens = normalized.toUpperCase().replace(/=$/, '').trim().split(/\s+/);
    if (tokens[0] === 'TAF') tokens.shift();
    const kind = ['AMD', 'COR'].includes(tokens[0]) ? tokens.shift() : 'Routine';
    const station = tokens.shift();
    const issue = /^(\d\d)(\d\d)(\d\d)Z$/.exec(tokens.shift() || '');
    if (station !== 'WAWP' || !issue || +issue[2] > 23 || +issue[3] > 59 || issueDate.slice(-2) !== issue[1]) {
        throw new Error('Expected one WAWP TAF with an issue group matching the UTC date.');
    }
    if (tokens.some(token => ['TAF', 'WAWP'].includes(token) || token.includes('='))) throw new Error('Import one message at a time.');
    const issued = utc(`${issueDate}T${issue[2]}:${issue[3]}:00Z`);
    if (!Number.isFinite(issued)) throw new Error('The UTC issue date is invalid.');
    if (tokens.length === 1 && tokens[0] === 'NIL') return { raw, normalized, source, issueDate, issued, kind, nil: true };
    const validity = /^(\d\d)(\d\d)\/(\d\d)(\d\d)$/.exec(tokens.shift() || '');
    if (!validity || !tokens.length) throw new Error('A WAWP validity group and forecast body are required.');
    const starts = calendarHours(issued, +validity[1], +validity[2]).filter(time => time >= issued - DAY && time <= issued + DAY);
    const windows = starts.flatMap(start => calendarHours(start, +validity[3], +validity[4])
        .filter(end => end > start && end - start <= 30 * HOUR && end >= issued)
        .map(end => ({ start, end })));
    if (windows.length !== 1) throw new Error('Unable to resolve a unique UTC validity window.');
    return { raw, normalized, source, issueDate, issued, kind, ...windows[0], cancelled: tokens.length === 1 && tokens[0] === 'CNL' };
}

function parseAirport(payload, now) {
    const checked = Date.parse(payload?.checked_at_utc);
    if (payload?.schema !== 'titan-bmkg-aviation-v1' || payload.station !== 'WAWP' ||
        !Number.isFinite(checked) || checked > now || now - checked >= AVIATION_CACHE) throw new Error('Invalid BMKG aviation snapshot.');
    let taf = null;
    if (typeof payload.taf === 'string') {
        const issue = /^TAF\s+(?:(?:AMD|COR)\s+)?WAWP\s+(\d\d)\d{4}Z(?:\s|\|)/i.exec(payload.taf);
        if (issue) {
            const date = [0, 1, 2, 3].map(day => new Date(checked - day * DAY).toISOString().slice(0, 10))
                .find(candidate => candidate.slice(-2) === issue[1]);
            if (date) {
                try {
                    const record = parseTaf(payload.taf, date, AVIATION_SOURCE);
                    if (record.issued <= checked && checked - record.issued <= 72 * HOUR) {
                        taf = { ...record, received_utc: payload.checked_at_utc, via_api: true };
                    }
                } catch (_) { /* The observation has independent validation. */ }
            }
        }
    }
    const report = payload.observation;
    const at = Date.parse(report?.observed_at_utc);
    const observation = typeof report?.raw === 'string' && report.raw.length <= 400 &&
        /^(METAR|SPECI)(?: COR)? WAWP /.test(report.raw) && at <= checked && now - at <= HOUR ? report : null;
    return { checked, taf, observation };
}

function tafAt(records, at) {
    const ranked = [...records].sort((a, b) => b.issued - a.issued || Number(b.kind === 'COR') - Number(a.kind === 'COR'));
    const latest = ranked.find(record => record.issued <= at) || null;
    if (!latest) return { status: ranked.length ? 'Awaiting issue time' : 'No issued TAF imported', active: null, latest: ranked[0] || null };
    const applicable = ranked.filter(record => record.issued <= at && record.start <= at && at < record.end);
    const selected = applicable[0];
    if (latest.nil && (!selected || latest.issued >= selected.issued)) return { status: 'Latest message NIL · confirm with source', active: null, latest };
    if (selected && applicable.some(record =>
        record.issued === selected.issued && (record.kind === 'COR') === (selected.kind === 'COR') &&
        (record.normalized ?? record.raw) !== (selected.normalized ?? selected.raw))) {
        return { status: 'Conflicting imports · confirm with source', active: null, latest };
    }
    if (selected?.cancelled) return { status: 'Cancelled for this window', active: null, latest: selected };
    if (selected) return { status: 'Applicable to review time', active: selected, latest };
    return { status: latest.start > at ? 'Validity has not started' : 'Outside validity', active: null, latest };
}

/* Determine which issued messages applied during the requested period.
 * Never substitute a later-issued amendment retrospectively. */
function tafForPeriod(records, period, created) {
    if(!period)return tafAt(records,created);
    const start=Date.parse(period.start_utc),end=Date.parse(period.end_utc);
    if(!Number.isFinite(start)||!Number.isFinite(end)||start>=end)return {status:'Invalid review period',active:null,latest:null,applicable:[],segments:[]};
    const eligible=records.filter(r=>r.issued<=created);
    const latest=[...eligible].sort((a,b)=>(b.received_utc?Date.parse(b.received_utc):b.issued)-(a.received_utc?Date.parse(a.received_utc):a.issued)||b.issued-a.issued)[0]||null;
    const breaks=[...new Set([start,end,...eligible.flatMap(r=>[r.issued,r.start,r.end]).filter(t=>Number.isFinite(t)&&t>start&&t<end)])].sort((a,b)=>a-b);
    const segments=breaks.slice(0,-1).map((t,i)=>{const state=tafAt(eligible,t);return {start_utc:new Date(t).toISOString(),end_utc:new Date(breaks[i+1]).toISOString(),status:state.status,active:state.active};});
    const applicable=[...new Set(segments.map(s=>s.active).filter(Boolean))];
    return {status:applicable.length?(segments.some(s=>!s.active)?'Partial TAF coverage in review period — inspect uncovered intervals':'Applicable TAF evidence for review period'):'No issued TAF applicable to review period',latest,active:applicable.at(-1)||null,applicable,segments};
}

function parseBmkg(payload) {
    if (payload?.lokasi?.adm4 !== LOCATION || !Array.isArray(payload.data?.[0]?.cuaca)) throw new Error('Unexpected Tanggetada forecast response.');
    const numeric = value => typeof value === 'number' && Number.isFinite(value) ? value : null;
    const rows = payload.data[0].cuaca.flat().map(row => ({
        valid: utc(row.utc_datetime), analysis: utc(row.analysis_date),
        weather: typeof row.weather_desc === 'string' ? row.weather_desc.slice(0, 80) : '',
        temperature: numeric(row.t), wind: numeric(row.ws),
        direction: typeof row.wd === 'string' ? row.wd.slice(0, 8) : ''
    })).filter(row => Number.isFinite(row.valid) && Number.isFinite(row.analysis) && row.analysis <= row.valid);
    if (!rows.length) throw new Error('BMKG returned no usable Tanggetada forecasts.');
    const analysis = Math.max(...rows.map(row => row.analysis));
    const sameCycle = rows.filter(row => row.analysis === analysis).sort((a, b) => a.valid - b.valid);
    const unique = new Map();
    for (const row of sameCycle) {
        if (unique.has(row.valid) && JSON.stringify(unique.get(row.valid)) !== JSON.stringify(row)) throw new Error('Conflicting BMKG forecast slots.');
        unique.set(row.valid, row);
    }
    return { analysis, rows: [...unique.values()] };
}

const knots = kmh => Number.isFinite(kmh) ? kmh / 1.852 : null;
const rounded = (number, unit) => Number.isFinite(number) ? `${Math.round(number)} ${unit}` : '—';
const rain = number => Number.isFinite(number) ?
    number > 0 && number < .1 ? '<0.1 mm' : `${Math.round(number * 10) / 10} mm` : '—';
const api = { BMKG_API, BMKG_PAGE, TAF_PAGE, AVIATION_CACHE, parseAirport, parseTaf, tafAt, tafForPeriod, parseBmkg, knots, rounded, rain };
if (typeof module !== 'undefined' && module.exports) module.exports = api;
else root.TitanForecastReference = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);

function setupForecastReferences() {
    const el = id => document.getElementById(id);
    const reference = TitanForecastReference;
    const key = 'titan:wawp:issued-taf:v1';
    const lifetime = 12 * 3600000;
    let records = [];
    let started = null;
    let bmkg = null;
    let request = null;
    let airportUrl;
    try {
        const url = new URL(document.querySelector('meta[name="titan-bmkg-aviation-proxy"]')?.content);
        if (url.protocol === 'https:' && url.pathname === '/bmkg-aviation' && !url.search && !url.hash &&
            !url.username && !url.password) airportUrl = url.href;
    } catch (_) { /* API not configured */ }
    let airport = null;
    let airportRequest = null;
    let airportAttempt = -Infinity;
    let airportFailed = false;
    const iso = epoch => new Date(epoch).toISOString();
    const label = (epoch, zone) => TitanPreview.label(epoch, zone);
    const slotTime = new Intl.DateTimeFormat('en-GB', {
        timeZone: 'Asia/Makassar', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'
    });
    const { rounded, rain, knots } = reference;
    const text = (tag, content) => Object.assign(document.createElement(tag), { textContent: content });

    function clear() {
        records = [];
        started = null;
        try { sessionStorage.removeItem(key); } catch (_) { /* cache disabled */ }
    }

    try {
        const saved = JSON.parse(sessionStorage.getItem(key));
        if (saved && Number.isFinite(saved.started) && Date.now() >= saved.started && Date.now() - saved.started < lifetime && Array.isArray(saved.records)) {
            records = saved.records.slice(0, 8).map(record => ({...reference.parseTaf(record.raw, record.issueDate, record.source),received_utc:typeof record.received_utc==='string'&&Number.isFinite(Date.parse(record.received_utc))?record.received_utc:null}));
            started = saved.started;
        } else clear();
    } catch (_) { clear(); }

    function currentAirport(now) {
        return !airportFailed && airport && now >= airport.checked && now - airport.checked < reference.AVIATION_CACHE ? airport : null;
    }

    function availableTafs(now) {
        if (started !== null && now - started >= lifetime) clear();
        const automatic = currentAirport(now)?.taf;
        return automatic ? [automatic, ...records.filter(record => record.issued !== automatic.issued ||
            record.normalized !== automatic.normalized)] : records;
    }

    function comparison(now,period) {
        const current = typeof terminalCurrent === 'function' && terminalCurrent();
        const point = current ? terminalState : null;
        const byTime = new Map((point?.rows || []).map(row => [previewValidEpoch(row.Datetime), row]));
        const fresh = bmkg && now >= bmkg.analysis && now - bmkg.analysis <= 24 * 3600000;
        const rows = fresh ? bmkg.rows.filter(row => period ? row.valid >= Date.parse(period.start_utc) && row.valid <= Date.parse(period.end_utc) : row.valid >= now).slice(0, period ? undefined : 4).map(row => {
            const model = byTime.get(row.valid);
            return { ...row, model: model ? {
                temperature: TitanPreview.numeric(model.Temperature), wind: TitanPreview.numeric(model.Wind),
                rain: TitanPreview.numeric(model.Rain)
            } : null };
        }) : [];
        return { rows, fresh: Boolean(fresh), analysis: bmkg?.analysis ?? null, readAt: bmkg?.readAt ?? null,
            point: point ? { as_of_utc: point.manifest.as_of_utc, expires_at_utc: point.manifest.expires_at_utc,
                rows_sha256: point.manifest.rows_sha256, models: point.manifest.models,
                provider_initialization_available: point.manifest.provider_initialization_available === true,
                valid_start_utc: iso(previewValidEpoch(point.rows[0].Datetime)),
                valid_end_utc: iso(previewValidEpoch(point.rows.at(-1).Datetime)) } : null };
    }

    function renderTable(table, headings, rows) {
        table.replaceChildren();
        const head = table.createTHead().insertRow();
        for (const heading of headings) {
            const cell = text('th', heading);
            cell.scope = 'col';
            head.append(cell);
        }
        const body = table.createTBody();
        for (const row of rows) {
            const tr = body.insertRow();
            for (const cell of row) tr.append(text('td', cell));
        }
    }

    function render() {
        const now = Date.now();
        const available = availableTafs(now);
        const state = reference.tafAt(available, now);
        const shown = state.active || state.latest;
        el('issued-taf-status').textContent = state.status + (shown ? ` · ${shown.kind} · issued ${label(shown.issued, 'UTC')}` : '');
        el('issued-taf-validity').textContent = shown?.start === undefined ? '' : `${label(shown.start, 'UTC')} → ${label(shown.end, 'UTC')}`;
        el('issued-taf-source').textContent = shown ? `Source: ${shown.source}` : '';
        el('issued-taf-code').textContent = shown?.raw || '';
        el('issued-taf-original').hidden = !shown;
        const history = el('issued-taf-history');
        history.replaceChildren();
        const others = available.filter(record => record !== shown).sort((a, b) => b.issued - a.issued);
        el('issued-taf-previous').hidden = !others.length;
        for (const record of others) history.append(text('li', `${record.kind} · ${label(record.issued, 'UTC')} · ${record.source}\n${record.raw}`));

        const live = currentAirport(now);
        const checked = airport ? ` · Last successful check ${label(airport.checked, 'WITA')}` : '';
        const feedStatus = live ? (live.taf ? 'BMKG API · TAF received' : 'BMKG API · no usable TAF') :
            airportRequest ? 'Checking BMKG API…' : 'BMKG API unavailable';
        el('issued-taf-api-status').textContent = airportUrl ? feedStatus + checked : '';
        const observation = live?.observation;
        const showObservation = observation && now - Date.parse(observation.observed_at_utc) <= 3600000;
        el('issued-taf-api-observation').hidden = !showObservation;
        el('issued-taf-api-metar').textContent = showObservation ?
            `${label(Date.parse(observation.observed_at_utc), 'WITA')}\n${observation.raw}` : '';

        const view = comparison(now);
        const next = view.rows[0];
        el('bmkg-tanggetada-next').textContent = next ?
            `Next · ${slotTime.format(next.valid)} WITA · ${next.weather || '—'} · ${rounded(next.temperature, '°C')}` : '';
        if (!request) el('bmkg-tanggetada-status').textContent = view.analysis === null ?
            'BMKG forecast unavailable' : `BMKG · updated ${label(view.analysis, 'WITA')}${next ? '' : ' · no current slots'}`;
        const table = el('bmkg-tanggetada-table');
        const titanTable = el('bmkg-tanggetada-titan');
        const matched = view.rows.filter(row => row.model);
        table.hidden = !next;
        el('bmkg-tanggetada-empty').hidden = Boolean(next);
        el('bmkg-tanggetada-comparison').hidden = !matched.length;
        renderTable(table, ['WITA', 'Cuaca', 'Suhu', 'Angin'], view.rows.map(row => [
            slotTime.format(row.valid), row.weather || '—', rounded(row.temperature, '°C'),
            row.wind == null ? '—' : `${rounded(knots(row.wind), 'kt')} ${row.direction}`.trim()
        ]));
        renderTable(titanTable, ['WITA', 'Suhu', 'Angin', 'Hujan'], matched.map(row => [
            slotTime.format(row.valid), rounded(row.model.temperature, '°C'), rounded(row.model.wind, 'kt'), rain(row.model.rain)
        ]));
    }

    el('issued-taf-date').value = iso(Date.now()).slice(0, 10);
    el('issued-taf-import').addEventListener('submit', event => {
        event.preventDefault();
        const result = el('issued-taf-import-status');
        try {
            const now = Date.now();
            availableTafs(now);
            const record = {...reference.parseTaf(el('issued-taf-input').value, el('issued-taf-date').value, el('issued-taf-reference').value), received_utc:iso(now)};
            if (record.issued > now || now - record.issued > 72 * 3600000) throw new Error('Use an issued message from the last 72 hours.');
            if (!records.some(other => other.raw === record.raw && other.issued === record.issued)) {
                records = [...records, record].sort((a, b) => b.issued - a.issued).slice(0, 8);
                started ??= now;
                try { sessionStorage.setItem(key, JSON.stringify({ started, records })); } catch (_) { /* retain for this page */ }
            }
            el('issued-taf-input').value = '';
            result.textContent = 'Imported into this shift review.';
            render();
        } catch (error) { result.textContent = error.message; }
    });

    function refresh() {
        if (request) return request;
        el('bmkg-tanggetada-status').textContent = 'Checking BMKG forecast…';
        request = fetch(reference.BMKG_API, { credentials: 'omit', signal: AbortSignal.timeout(8000) })
            .then(response => { if (!response.ok) throw new Error('BMKG fetch failed'); return response.json(); })
            .then(payload => { bmkg = { ...reference.parseBmkg(payload), readAt: Date.now() }; })
            .catch(() => { /* retain a prior eligible snapshot and its timestamp */ })
            .finally(() => { request = null; render(); });
        return request;
    }

    function refreshAirport() {
        const now = Date.now();
        if (!airportUrl || airportRequest || document.hidden || now - airportAttempt < reference.AVIATION_CACHE) return;
        airportAttempt = now;
        airportRequest = fetch(airportUrl, { credentials: 'omit', cache: 'no-store', signal: AbortSignal.timeout(8000) })
            .then(response => { if (!response.ok) throw new Error('BMKG aviation unavailable'); return response.json(); })
            .then(payload => { airport = reference.parseAirport(payload, Date.now()); airportFailed = false; })
            .catch(() => { airportFailed = true; })
            .finally(() => { airportRequest = null; render(); });
    }

    el('bmkg-tanggetada-refresh').addEventListener('click', refresh);
    el('issued-taf-clear').addEventListener('click', () => {
        clear();
        el('issued-taf-import-status').textContent = 'Imported messages cleared from this tab.';
        render();
    });
    el('bmkg-tanggetada-detail').addEventListener('toggle', render);
    render();
    refresh();
    refreshAirport();
    setInterval(() => { refreshAirport(); render(); }, 30000);
    document.addEventListener('visibilitychange', refreshAirport);
    return { snapshot: (now, period) => {
        const entries = availableTafs(now);
        const live = currentAirport(now);
        const observation = live?.observation;
        return {
            taf: period ? reference.tafForPeriod(entries, period, now) : reference.tafAt(entries, now),
            tafHistory: [...entries],
            airport: { checked_at_utc: airport ? iso(airport.checked) : null, current: Boolean(live),
                observation: observation && now - Date.parse(observation.observed_at_utc) <= 3600000 ? observation : null },
            bmkg: comparison(now, period)
        };
    } };
}
