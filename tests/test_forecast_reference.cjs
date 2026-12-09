const test = require('node:test');
const assert = require('node:assert/strict');
const { parseAirport, parseTaf, tafAt, parseBmkg, knots, rounded, rain } = require('../docs/forecast-reference.js');
const { manifestFor, renderReport } = require('../docs/shift-report.js');
const ms = Date.parse;

test('automatic TAF resolves a recent UTC issue date, retains the original and expires', () => {
    const checked = '2027-01-01T00:05:00.000Z';
    const raw = 'TAF WAWP 312300Z 0100/0200 12007KT 9999 SCT020|TEMPO 0103/0106 4000 SHRA=';
    const payload = { schema:'titan-bmkg-aviation-v1', station:'WAWP', checked_at_utc:checked, taf:raw };
    const now = ms(checked);
    const {taf} = parseAirport(payload, now);
    assert.equal(taf.issueDate, '2026-12-31');
    assert.equal(taf.raw, raw);
    assert.equal(taf.via_api, true);
    const copied = parseTaf(raw.replace('|',' '), '2026-12-31', 'Manual fixture');
    assert.equal(tafAt([taf,copied], now).active, taf);
    assert.equal(tafAt([taf], ms('2027-01-02T00:00:00Z')).active, null);
    assert.equal(parseAirport({...payload,taf:raw.replace('312300Z','012300Z')},now).taf,null);
    assert.throws(() => parseAirport(payload, now + 300000), /Invalid/);
    assert.throws(() => parseAirport({...payload,station:'WAAA'}, now), /Invalid/);
});

test('WAWP TAF retains TAC and UTC validity across month rollover', () => {
    const raw = 'TAF WAWP 312300Z 0100/0124 12007KT 9999 SCT020\nTEMPO 0103/0106 4000 SHRA=';
    const taf = parseTaf(raw, '2026-12-31', 'Station archive fixture');
    assert.equal(taf.raw, raw);
    assert.equal(taf.start, ms('2027-01-01T00:00:00Z'));
    assert.equal(taf.end, ms('2027-01-02T00:00:00Z'));
    assert.equal(tafAt([taf], taf.end).active, null);
    assert.throws(() => parseTaf(raw, '2026-12-30', 'Fixture'), /issue group/);
    assert.throws(() => parseTaf(raw.replace('WAWP', 'WAAA'), '2026-12-31', 'Fixture'), /WAWP/);
});

test('the applicable message honors amendments, corrections, cancellation and a later validity', () => {
    const parse = raw => parseTaf(raw, '2026-12-08', 'Station archive fixture');
    const first = parse('TAF WAWP 080500Z 0806/0906 12007KT 9999 SCT020=');
    const later = parse('TAF WAWP 081100Z 0812/0912 10008KT 9999 SCT020=');
    const amend = parse('TAF AMD WAWP 080930Z 0809/0906 12008KT 4000 SHRA BKN015=');
    const corrected = parse('TAF COR WAWP 080930Z 0809/0906 12008KT 5000 SHRA BKN015=');
    const cancelled = parse('TAF AMD WAWP 081130Z 0811/0906 CNL=');
    const at = ms('2026-12-08T11:20:00Z');
    assert.equal(tafAt([later, first], at).active, first);
    assert.equal(tafAt([later, amend, first], at).active, amend);
    assert.equal(tafAt([later, amend, corrected, first], at).active, corrected);
    const conflicting = parse(amend.raw.replace('4000 SHRA', '3000 TSRA'));
    assert.match(tafAt([amend, conflicting], at).status, /Conflicting/);
    assert.equal(tafAt([first, corrected, later, cancelled], ms('2026-12-08T11:35:00Z')).active, null);
    assert.equal(tafAt([first, corrected, later], ms('2026-12-08T12:00:00Z')).active, later);
    const nil = parse('TAF WAWP 081140Z NIL=');
    assert.match(tafAt([later, nil, first], ms('2026-12-08T11:50:00Z')).status, /NIL/);
});

test('BMKG comparison uses the current cycle, exact UTC time and original units', () => {
    const slot = { utc_datetime:'2026-12-08 01:00:00', analysis_date:'2026-12-07T12:00:00', t:29, ws:8.1, wd:'NW', weather_desc:'Cerah' };
    const payload = { lokasi:{adm4:'74.01.18.2002'}, data:[{cuaca:[[slot, {...slot, analysis_date:'2026-12-07T00:00:00'}]]}] };
    const result = parseBmkg(payload);
    assert.equal(result.rows.length, 1);
    assert.equal(result.rows[0].wind, 8.1);
    assert.equal(rounded(knots(result.rows[0].wind), 'kt'), '4 kt');
    assert.equal(rounded(knots(null), 'kt'), '—');
    assert.equal(rain(0.04), '<0.1 mm');
    assert.equal(result.rows[0].valid, ms('2026-12-08T01:00:00Z'));
    assert.equal(result.analysis, ms('2026-12-07T12:00:00Z'));
    assert.throws(() => parseBmkg({...payload, lokasi:{adm4:'74.01.18.2001'}}), /Unexpected/);
});

test('brief report omits legacy chart bytes and preserves a safely encoded evidence manifest', () => {
    const created = ms('2026-12-08T11:20:00Z');
    const raw = 'TAF WAWP 080500Z 0806/0906 12007KT 9999 SCT020=';
    const taf = parseTaf(raw, '2026-12-08', 'Station archive fixture');
    const draft = '<img onerror=alert(1)> Pantau wind gust dan wind shear.';
    const report = { created, id:'sample', observations:{status:'AWOS 2 min old · BMKG Aviation API report 5 min old'},
        reviewed:['3 · Nowcast'], notes:{'Forecaster synthesis':draft},
        sources:{taf:tafAt([taf], created), tafHistory:[taf], bmkg:{analysis:null, readAt:null, rows:[], point:null},
            bmkgPage:'https://www.bmkg.go.id/cuaca/prakiraan-cuaca/74.01.18.2002'},
        charts:[{id:'chart', captured:created, title:'Hourly rain', image:'data:image/png;base64,iVBORw0KGgo=', context:'Valid 11 UTC'}] };
    const html = renderReport(report);
    assert(!html.includes('data:image/'));
    assert(html.includes(raw));
    const visible = html.split('<script type="application/json"')[0];
    assert(visible.indexOf('Diagnosis atmosfer') < visible.indexOf('TAF terbaru yang diterima'));
    assert.match(visible, /AWOS · 2 menit lalu · Laporan BMKG Aviation API · 5 menit lalu/);
    assert.match(visible, /TAF berlaku pada waktu ini/);
    assert(visible.includes('<em lang="en">nowcast</em>'));
    assert(visible.includes('Pantau <em lang="en">wind gust</em> dan <em lang="en">wind shear</em>.'));
    assert(!html.includes('Gambar 1. Hourly rain'));
    assert(html.includes('&lt;img onerror=alert(1)&gt;'));
    assert(!html.includes('<img onerror='));
    assert.equal(manifestFor(report).charts, undefined);
    assert.equal(manifestFor(report).issued_taf.active.raw, raw);
    assert.equal(manifestFor(report).forecaster_notes['Forecaster synthesis'], draft);
});

// The published same-origin snapshot retains source collection time and fails closed.
{
    const ref = require('../docs/forecast-reference.js');
    const now = Date.parse('2026-12-08T12:00:00Z');
    const payload = {schema:'titan-bmkg-tanggetada-v1',source:ref.BMKG_API,retrieved_at_utc:'2026-12-08T11:30:00Z',forecast:{lokasi:{adm4:'74.01.18.2002'},data:[{cuaca:[[{utc_datetime:'2026-12-08T15:00:00Z',analysis_date:'2026-12-08T09:00:00Z',weather_desc:'Berawan',t:30,ws:7.4,wd:'NW'}]]}]}};
    assert.equal(ref.parseBmkgSnapshot(payload,now).readAt,Date.parse(payload.retrieved_at_utc));
    assert.throws(()=>ref.parseBmkgSnapshot(payload,now+25*3600000),/expired/i);
    assert.throws(()=>ref.parseBmkgSnapshot({...payload,source:'https://example.com'},now),/invalid/i);
    assert.throws(()=>ref.parseBmkgSnapshot({...payload,retrieved_at_utc:'2026-12-08T13:00:00Z'},now),/invalid/i);
}
