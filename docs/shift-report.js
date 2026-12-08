/* Browser-local report snapshots. Charts use the exact displayed product. */
(function(root){
'use strict';

const escape = value => String(value ?? '').replace(/[&<>"']/g, char => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
})[char]);
const imagePattern = /^data:image\/(?:png|webp|jpeg);base64,[a-zA-Z0-9+/]+={0,2}$/;
const iso = value => Number.isFinite(value) ? new Date(value).toISOString() : null;
const pretty = (value, offset, zone) => Number.isFinite(value) ? `${new Date(value + offset * 3600000).toISOString().slice(0, 16).replace('T', ' ')} ${zone}` : '—';

function manifestFor(report) {
    const { sources, charts } = report;
    return {
        schema: 'wawp-shift-report-v1', station: 'WAWP', created_utc: iso(report.created),
        report_id: report.id, implementation: 'titan-shift-report-v1',
        issued_taf: sources.taf, issued_taf_import_history: sources.tafHistory,
        observation_snapshot: report.observations,
        bmkg: { adm4: '74.01.18.2002', source: sources.bmkgUrl, analysis_utc: iso(sources.bmkg.analysis),
            retrieved_utc: iso(sources.bmkg.readAt), comparison_slots: sources.bmkg.rows },
        point_guidance: sources.bmkg.point,
        charts: charts.map(({ image, ...metadata }) => metadata),
        reviewed: report.reviewed
    };
}

function renderReport(report) {
    const { sources, observations } = report;
    const taf = sources.taf.active || sources.taf.latest;
    const notes = Object.entries(report.notes).filter(([, note]) => note.trim());
    const line = (label, value) => `<div><dt>${escape(label)}</dt><dd>${escape(value)}</dd></div>`;
    const tableRows = sources.bmkg.rows.map(row => `<tr><td>${escape(pretty(row.valid, 8, 'WITA'))}</td><td>${escape(row.weather || '—')} · ${escape(row.temperature ?? '—')} °C · ${escape(row.wind ?? '—')} km/h ${escape(row.direction)}</td><td>${row.model ? `${escape(row.model.temperature ?? '—')} °C · ${escape(row.model.wind ?? '—')} kt · ${escape(row.model.rain ?? '—')} mm/output h` : '—'}</td></tr>`).join('');
    const charts = report.charts.filter(chart => imagePattern.test(chart.image));
    const embeddedManifest = JSON.stringify(manifestFor(report)).replaceAll('<', '\\u003c');
    return `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>${escape(report.id)}</title>
<style>
*{box-sizing:border-box}body{margin:0 auto;max-width:900px;padding:22px;color:#172b3c;background:#fff;font:14px/1.45 system-ui,sans-serif}header{border-bottom:2px solid #245679;margin-bottom:12px;padding:0 0 10px}h1{font-size:1.55rem;margin:0;color:#173d5b}h2{font-size:1rem;border-bottom:1px solid #cedbe5;margin:16px 0 6px;padding-bottom:4px}p{margin:4px 0}small,figcaption{color:#445a6c}a{color:#1b5b88}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#edf4f8;padding:8px;font:12px/1.4 ui-monospace,monospace}dl{display:grid;grid-template-columns:1fr 1fr;gap:5px 14px;margin:6px 0}dt{font-weight:650}dd{margin:0;white-space:pre-wrap;overflow-wrap:anywhere}table{border-collapse:collapse;width:100%;font-size:.89em}th,td{padding:5px 7px;border-bottom:1px solid #cedbe5;text-align:left}th{background:#eef4f8}figure{margin:9px 0 18px;break-inside:avoid}figure img{display:block;width:auto;max-width:100%;max-height:175mm;object-fit:contain;margin:6px auto}figcaption{overflow-wrap:anywhere}button{float:right;font:inherit;padding:5px 10px}section{break-inside:auto}tr,dl>div,pre{break-inside:avoid}@media(max-width:530px){body{padding:12px}dl{grid-template-columns:1fr}}@media print{@page{size:A4;margin:13mm}body{padding:0;max-width:none;font-size:10pt}button{display:none}.appendix{break-before:page}figure{break-inside:avoid}}
</style><body class="wawp-report"><header><button type="button" onclick="window.print()">Print / Save PDF</button><h1>Laporan Analisis Cuaca WAWP</h1><p>Sangia Nibandera · TITAN shift review</p><small>${escape(pretty(report.created, 8, 'WITA'))} · ${escape(pretty(report.created, 0, 'UTC'))} · ${escape(report.id)}</small></header>
<main><section><h2>Issued TAF &amp; station snapshot</h2><p>${escape(sources.taf.status)}${taf ? ` · ${escape(taf.kind)} · ${escape(taf.source)}` : ''}</p>
${taf ? `<small>Issued ${escape(pretty(taf.issued, 0, 'UTC'))}${taf.start === undefined ? '' : ` · Valid ${escape(pretty(taf.start, 0, 'UTC'))} → ${escape(pretty(taf.end, 0, 'UTC'))}`}</small><pre>${escape(taf.raw)}</pre>` : ''}
<p>${escape(observations.metarTime)} · ${escape(observations.metar)}</p><p>${escape(observations.awosTime)} · ${escape(observations.wind)} · T/Td ${escape(observations.temperature)}</p><small>${escape(observations.status)}</small></section>
<section><h2>Shift assessment</h2>${notes.length ? `<dl>${notes.map(([name, note]) => line(name, note)).join('')}</dl>` : '<p>No shift notes recorded.</p>'}<small>Reviewed: ${escape(report.reviewed.join(' · ') || '—')}</small></section>
<section><h2>BMKG Tanggetada and TITAN guidance</h2><p><a href="${escape(sources.bmkgPage)}">BMKG Desa Tanggetada</a> · updated ${escape(pretty(sources.bmkg.analysis, 8, 'WITA'))}</p>
${tableRows ? `<table><thead><tr><th>Valid WITA</th><th>BMKG village forecast</th><th>TITAN model guidance · exact valid hour</th></tr></thead><tbody>${tableRows}</tbody></table>` : '<p>No current Tanggetada comparison slots.</p>'}</section>
${charts.length ? `<section class="appendix"><h2>Chart appendix</h2>${charts.map(chart => `<figure><strong>${escape(chart.title)}</strong><img src="${chart.image}" alt="${escape(chart.title)}"><figcaption>${escape(chart.context)} · captured ${escape(pretty(chart.captured, 0, 'UTC'))}</figcaption></figure>`).join('')}</section>` : ''}
</main><script type="application/json" id="titan-report-manifest">${embeddedManifest}</script></body></html>`;
}

const api = { manifestFor, renderReport, imagePattern };
if (typeof module !== 'undefined' && module.exports) module.exports = api;
else root.TitanShiftReport = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);

function setupShiftReport(snapshot) {
    const el = id => document.getElementById(id);
    const status = el('shift-report-status');
    const mediaKey = 'titan:wawp:report-charts:v1';
    const lifetime = 12 * 3600000;
    const limit = 3;
    const maxImageLength = 900000;
    let charts = [];
    let last = null;
    const now = () => Date.now();
    const stamp = epoch => new Date(epoch).toISOString();
    const text = (tag, content) => Object.assign(document.createElement(tag), { textContent: content });

    function saveCharts() {
        try {
            if (charts.length) sessionStorage.setItem(mediaKey, JSON.stringify(charts));
            else sessionStorage.removeItem(mediaKey);
            return true;
        } catch (_) { return false; }
    }

    try {
        const saved = JSON.parse(sessionStorage.getItem(mediaKey));
        if (Array.isArray(saved)) charts = saved.slice(0, limit).filter(chart =>
            chart && Number.isFinite(chart.captured) && now() >= chart.captured && now() - chart.captured < lifetime &&
            typeof chart.image === 'string' && chart.image.length <= maxImageLength && TitanShiftReport.imagePattern.test(chart.image));
    } catch (_) { /* use an empty chart tray */ }

    function renderCharts() {
        charts = charts.filter(chart => now() - chart.captured < lifetime);
        const list = el('shift-report-charts');
        list.replaceChildren();
        for (const [index, chart] of charts.entries()) {
            const li = text('li', chart.title);
            const button = text('button', 'Remove');
            button.type = 'button';
            button.setAttribute('aria-label', `Remove ${chart.title}`);
            button.onclick = () => { charts.splice(index, 1); saveCharts(); renderCharts(); };
            li.append(button);
            list.append(li);
        }
        el('shift-report-chart-count').textContent = `${charts.length} / ${limit} charts`;
    }

    function addChart(chart) {
        renderCharts();
        if (!TitanShiftReport.imagePattern.test(chart.image) || chart.image.length > maxImageLength) throw new Error('This chart exceeds the per-chart cache limit.');
        const index = charts.findIndex(existing => existing.id === chart.id);
        if (index >= 0) charts[index] = chart;
        else if (charts.length < limit) charts.push(chart);
        else throw new Error('Remove a chart from the report before adding another.');
        const cached = saveCharts();
        renderCharts();
        return cached ? 'Added to shift report.' : 'Added for this page. Export before refreshing.';
    }

    function dataUrl(blob) {
        return new Promise((resolve, reject) => {
            const reader = new FileReader();
            reader.onload = () => resolve(reader.result);
            reader.onerror = reject;
            reader.readAsDataURL(blob);
        });
    }

    async function capture(button, message, operation) {
        button.disabled = true;
        message.textContent = 'Capturing chart…';
        try { message.textContent = addChart(await operation()); }
        catch (error) { message.textContent = error.message || 'Chart capture unavailable.'; }
        finally { button.disabled = false; }
    }

    const pointButton = el('report-capture-point');
    pointButton.onclick = () => capture(pointButton, el('report-point-status'), async () => {
        const select = el('report-point-chart');
        const id = select.value;
        const node = el(id);
        const chart = terminalMounts.get(node);
        if (!terminalCurrent() || !chart || !node.getClientRects().length) throw new Error('Open a current rendered meteogram chart.');
        const { manifest, rows } = terminalState;
        const title = select.selectedOptions[0].textContent;
        const captured = now();
        const start = stamp(previewValidEpoch(rows[0].Datetime));
        const end = stamp(previewValidEpoch(rows.at(-1).Datetime));
        const { imgURI } = await chart.dataURI({ scale: 1.5 });
        if (terminalMounts.get(node) !== chart || terminalState.rows !== rows || !terminalCurrent()) throw new Error('Guidance changed during capture. Try again.');
        return { id: `${id}:${manifest.rows_sha256}:${start}:${end}:${titanPreviewSettings().zone}`, title, image: imgURI, captured,
            context: `TITAN model guidance · valid ${start} to ${end} · collection ${manifest.as_of_utc}`,
            source: 'TITAN model guidance', valid_start_utc: start, valid_end_utc: end,
            display_zone: titanPreviewSettings().zone, point: { as_of_utc: manifest.as_of_utc, rows_sha256: manifest.rows_sha256, models: manifest.models } };
    });

    const spatialButton = el('report-capture-spatial');
    spatialButton.onclick = () => capture(spatialButton, el('report-spatial-status'), async () => {
        const frame = el('spatial-viewer');
        const panel = frame.contentDocument?.querySelector('#panels article .map img');
        if (!panel || panel.hidden) throw new Error('Select a spatial map. Use Focus to choose the report model.');
        const link = new URL(panel.currentSrc || panel.src);
        const frameUrl = new URL(frame.contentWindow.location.href);
        if (link.origin !== location.origin || !/\.(?:webp|png|jpe?g)$/i.test(link.pathname)) throw new Error('Choose a published TITAN map.');
        const card = panel.closest('article');
        const params = new URLSearchParams(frameUrl.hash.slice(1));
        const title = panel.alt;
        const context = [card.querySelector('.map-model-meta')?.textContent, frame.contentDocument.querySelector('#map-window')?.textContent,
            frame.contentDocument.querySelector('#freshness-status')?.textContent].filter(Boolean).join(' · ');
        const captured = now();
        const response = await fetch(link, { signal: AbortSignal.timeout(8000) });
        if (!response.ok) throw new Error('Map image unavailable.');
        const blob = await response.blob();
        if (blob.size > maxImageLength * .72 || !/^image\/(?:png|webp|jpeg)$/.test(blob.type)) throw new Error('Map image exceeds the per-chart cache limit or format.');
        if (!panel.isConnected || frame.contentWindow.location.href !== frameUrl.href) throw new Error('Map changed during capture. Try again.');
        return { id: link.href, title, image: await dataUrl(blob), context, captured, source: link.href,
            product: params.get('product'), domain: params.get('domain'), valid_utc: params.get('time'), window_utc: params.get('window'), display_zone: params.get('zone') };
    });

    function download(content, mime, name, preview = false) {
        const url = URL.createObjectURL(new Blob([content], { type: mime }));
        const a = document.createElement('a');
        a.href = url;
        if (preview) { a.target = '_blank'; a.rel = 'noopener'; }
        else a.download = name;
        a.click();
        setTimeout(() => URL.revokeObjectURL(url), 60000);
    }

    function exportReport(preview) {
        renderCharts();
        const created = now();
        const id = `WAWP-analysis-${stamp(created).replace(/[:.]/g, '-')}`;
        const report = { id, created, ...snapshot(created), charts: [...charts] };
        last = TitanShiftReport.manifestFor(report);
        download(TitanShiftReport.renderReport(report), 'text/html;charset=utf-8', `${id}.html`, preview);
        el('shift-export-manifest').disabled = false;
        status.textContent = preview ? 'Report opened. Use Print / Save PDF to save it.' : 'Report downloaded with embedded charts.';
    }

    el('shift-preview-report').onclick = () => exportReport(true);
    el('shift-export').onclick = () => exportReport(false);
    el('shift-export-manifest').onclick = () => {
        if (last) download(JSON.stringify(last, null, 2), 'application/json', `${last.report_id}.json`);
    };
    renderCharts();
    return { clear() { charts = []; last = null; saveCharts(); renderCharts(); el('shift-export-manifest').disabled = true; status.textContent = ''; } };
}
