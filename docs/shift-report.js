/* Compact browser-local shift report. No image attachment storage. */
(function(root){
'use strict';

const escape = value => String(value ?? '').replace(/[&<>"']/g, char => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
})[char]);
const iso = value => Number.isFinite(value) ? new Date(value).toISOString() : null;
const pretty = (value, offset, zone) => Number.isFinite(value) ? `${new Date(value + offset * 3600000).toISOString().slice(0, 16).replace('T', ' ')} ${zone}` : '—';
const utc = value => pretty(Date.parse(value), 0, 'UTC');
const reference = typeof module !== 'undefined' && module.exports ? require('./forecast-reference.js') : root.TitanForecastReference;
const evidence = typeof module !== 'undefined' && module.exports ? require('./report-evidence.js') : root.TitanReportEvidence;

function manifestFor(report) {
    const { sources } = report;
    return {
        schema: 'wawp-shift-report-v2', station: 'WAWP', created_utc: iso(report.created),
        report_id: report.id, implementation: 'titan-shift-report-brief-v1',
        review_period: report.period ?? null, visualization: report.visualization || 'none',
        issued_taf: sources.taf, issued_taf_history: sources.tafHistory ?? [],
        bmkg_aviation_snapshot: sources.airport ?? null,
        observation_snapshot: report.observations,
        bmkg: { adm4: '74.01.18.2002', source: sources.bmkgUrl, analysis_utc: iso(sources.bmkg.analysis),
            retrieved_utc: iso(sources.bmkg.readAt), comparison_slots: sources.bmkg.rows },
        point_guidance: sources.bmkg.point,
        guidance_summary: report.guidance ?? null,
        forecaster_notes: report.notes,
        reviewed: report.reviewed
    };
}

function renderReport(report) {
    const { sources, observations } = report;
    const { active, latest } = sources.taf;
    const point = sources.bmkg.point;
    const { rounded, knots, rain } = reference;
    const notes = new Map(Object.entries(report.notes).filter(([, note]) => note.trim()));
    const line = (label, value) => `<div><dt>${escape(label)}</dt><dd>${escape(value)}</dd></div>`;
    const note = (key, label, fallback = '') => {
        const value = notes.get(key) || fallback;
        notes.delete(key);
        return value ? `<p class="analysis"><b>${escape(label)}</b><br>${escape(value)}</p>` : '';
    };
    const tafBlock = (message, label) => message ? `<p><b>${escape(label)}</b> · ${escape(message.kind)} · ${escape(message.source)}</p>
<small>Terbit ${escape(pretty(message.issued, 0, 'UTC'))}${message.start === undefined ? '' : ` · Berlaku ${escape(pretty(message.start, 0, 'UTC'))}–${escape(pretty(message.end, 0, 'UTC'))}`}${message.received_utc ? (message.via_api ? ' · Diperiksa ' : ' · Diimpor ') + escape(evidence.wita(message.received_utc)) : ' · Waktu penerimaan tidak tersedia'}</small><pre>${escape(message.raw)}</pre>` : '';
    const tableRows = sources.bmkg.rows.slice(0,4).map(row => `<tr><td>${escape(pretty(row.valid, 8, 'WITA'))}</td><td>${escape(row.weather || '—')} · ${escape(rounded(row.temperature, '°C'))} · ${escape(rounded(knots(row.wind), 'kt'))} ${escape(row.direction)}</td><td>${row.model ? `${escape(rounded(row.model.temperature, '°C'))} · ${escape(rounded(row.model.wind, 'kt'))} · ${escape(rain(row.model.rain))}` : '—'}</td></tr>`).join('');
    const names=Object.keys(point?.models??{});
    const g=report.guidance;
    const fmt=(v,id)=>Number.isFinite(v)?(id==='rain'?(v>0&&v<.1?'<0.1':Number(v.toFixed(1)).toString()):String(Math.round(v))):'—';
    const range=(values,id)=>values?values.map(v=>fmt(v,id)).join('–'):'—';
    const guidanceRows=g?.points.map(p=>'<tr><td>'+escape(p.label)+' ('+escape(p.unit)+')</td><td>'+escape(range(p.range,p.id))+(p.peak?' · maks '+escape(evidence.wita(p.peak.valid_utc)):'')+'</td><td>'+(p.widest?escape(range([p.widest.min,p.widest.max],p.id))+' · '+escape(evidence.wita(p.widest.valid_utc)):'Tidak tersedia')+'</td><td>'+p.matched_hours+'/'+g.slots+'</td></tr>').join('')||'';
    const applicable=sources.taf.applicable??(active?[active]:[]);
    const duplicate=latest&&applicable.some(m=>m.raw===latest.raw&&m.issued===latest.issued);
    const embeddedManifest = JSON.stringify(manifestFor(report)).replaceAll('<', '\\u003c');
    return `<!doctype html><html lang="id"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>${escape(report.id)}</title>
<style>
*{box-sizing:border-box}body{margin:0 auto;max-width:900px;padding:22px;color:#172b3c;background:#fff;font:14px/1.38 system-ui,sans-serif}header{border-bottom:2px solid #245679;margin-bottom:12px;padding:0 0 10px}h1{font-size:1.55rem;margin:0;color:#173d5b}h2{font-size:1.08rem;border-bottom:1px solid #cedbe5;margin:12px 0 5px;padding-bottom:4px;break-after:avoid}p{margin:5px 0}small,figcaption{color:#445a6c}a{color:#1b5b88}.analysis,pre{white-space:pre-wrap;overflow-wrap:anywhere}.analysis{margin:7px 0 10px}pre{background:#edf4f8;padding:8px;font:12px/1.4 ui-monospace,monospace}dl{display:grid;grid-template-columns:1fr 1fr;gap:5px 14px;margin:6px 0}dt{font-weight:650}dd{margin:0;white-space:pre-wrap;overflow-wrap:anywhere}table{border-collapse:collapse;width:100%;font-size:.89em;table-layout:fixed;overflow-wrap:anywhere}th,td{padding:5px 7px;border-bottom:1px solid #cedbe5;text-align:left}th{background:#eef4f8}caption{text-align:left;font-weight:bold;margin-bottom:4px}figure{margin:6px 0;break-inside:avoid;min-width:0}figure svg{display:block;width:100%;max-height:52mm}figcaption{font-size:.82em;overflow-wrap:anywhere}button{float:right;font:inherit;padding:5px 10px}tr,dl>div,pre{break-inside:avoid}@media(max-width:530px){body{padding:12px}dl{grid-template-columns:1fr}}@media print{@page{size:A4;margin:13mm}body{padding:0;max-width:none;font-size:10pt}button{display:none}}
</style><body class="wawp-report"><header><button type="button" onclick="window.print()">Cetak / Simpan PDF</button><h1>Laporan Analisis Cuaca WAWP</h1><p>Stasiun Meteorologi Sangia Nibandera</p><small>Dibuat ${escape(pretty(report.created, 8, 'WITA'))} · ${escape(pretty(report.created, 0, 'UTC'))} · ${escape(report.id)}</small>
${report.period ? '<p><b>Periode analisis:</b> '+escape(evidence.wita(report.period.start_utc))+' – '+escape(evidence.wita(report.period.end_utc))+'</p>':''}${note('Review period','Catatan periode analisis')}</header>
<main><section><h2>1. Diagnosis atmosfer</h2>
${note('Atmospheric drivers','Pola regional, kelembapan, stabilitas, dan pemicu lokal','[Uraikan bagaimana kondisi atmosfer mendukung atau membatasi perkembangan cuaca di WAWP.]')}
</section>
<section><h2>2. Pengamatan terakhir dan nowcast</h2>
<dl>${line('METAR / SPECI', observations.metarTime)}${line('AWOS', observations.awosTime)}${line('Angin AWOS', observations.wind)}${line('Suhu / titik embun', observations.temperature)}</dl>
<pre>${escape(observations.metar)}</pre>
${sources.airport?.observation ? `<p><b>BMKG API METAR / SPECI</b> · ${escape(evidence.wita(sources.airport.observation.observed_at_utc))}</p><pre>${escape(sources.airport.observation.raw)}</pre>` : ''}
<dl>${line('Jarak pandang', observations.visibility)}${line('Cuaca', observations.weather)}${line('Awan', observations.sky)}${line('QNH', observations.qnh)}</dl>
<small>${escape(observations.status)}</small>
<p><small>Snapshot pengamatan terakhir pada saat pembuatan; bukan rekonstruksi historis.</small></p>${note('Observation evidence','Perubahan yang teramati')}${note('Nowcast','Perkembangan jangka pendek')}</section>
<section><h2>3. Panduan model terkini</h2>
${point ? '<p>Snapshot panduan WAWP '+escape(evidence.wita(point.as_of_utc))+' · '+escape(names.join(', ')||'model tidak diketahui')+'. '+(point.provider_initialization_available?'Inisialisasi per model tercatat di manifest.':'Inisialisasi penyedia belum tersedia; waktu koleksi bukan inisialisasi.')+'</p>':'<p>Panduan titik WAWP yang masih berlaku belum tersedia.</p>'}
${g ? '<p>Jam valid dalam periode: '+escape(evidence.wita(g.valid_start_utc))+' – '+escape(evidence.wita(g.valid_end_utc))+' · '+g.slots+' slot.</p><table><thead><tr><th>Parameter</th><th>Panduan TITAN (rentang)</th><th>Sebaran terlebar pada jam sama (min–maks)</th><th>Slot ≥2 model</th></tr></thead><tbody>'+guidanceRows+'</tbody></table><small>Rentang antarmodel deskriptif, bukan probabilitas. Nilai hilang tidak dianggap nol; slot tanpa ≥2 model tidak memiliki sebaran. '+escape(g.member_status)+'.</small>':'<p>Tidak ada panduan titik yang cocok dengan periode terpilih.</p>'}
${report.visualization&&report.visualization!=='none'?evidence.visualization(g,report.visualization):''}
</section>
<section><h2>4. TAF terakhir dan pembanding</h2><p>${escape(sources.taf.status)}</p>
${tafBlock(latest, duplicate?'TAF terakhir diterima · berlaku dalam periode':'TAF terakhir diterima')}${applicable.filter(m=>!latest||m.raw!==latest.raw||m.issued!==latest.issued).map(m=>tafBlock(m,'TAF yang berlaku dalam periode')).join('')}
${sources.taf.segments?.length ? '<p><b>Cakupan periode analisis</b></p><ul>'+sources.taf.segments.map(s=>'<li>'+escape(evidence.wita(s.start_utc))+' – '+escape(evidence.wita(s.end_utc))+' · '+escape(s.status)+'</li>').join('')+'</ul>':''}
${note('Issued TAF and warnings','Catatan TAF dan peringatan')}
<p><a href="${escape(sources.bmkgPage)}">BMKG Desa Tanggetada</a> · Diperbarui ${escape(pretty(sources.bmkg.analysis, 8, 'WITA'))}</p>
${tableRows ? `<table><caption>Pembanding Tanggetada · maksimal 4 slot awal</caption><thead><tr><th>Valid WITA</th><th>BMKG Desa Tanggetada</th><th>Panduan titik WAWP</th></tr></thead><tbody>${tableRows}</tbody></table><small>Angin dalam knot. Hujan TITAN per jam keluaran. Slot lengkap tercatat dalam manifest.</small>` : '<p>Slot perbandingan Tanggetada belum tersedia.</p>'}
${note('Forecast consistency','Kesesuaian TAF, pengamatan, dan panduan')}</section>
<section><h2>5. Analisis forecaster dan pemantauan</h2>
${note('Forecaster synthesis','Sintesis', '[Hubungkan pemicu, pengamatan, dan panduan. Tulis kondisi yang paling mungkin, jendela waktu, dan tingkat keyakinan di WAWP.]')}
${note('Uncertainty','Ketidakpastian')}${note('Monitoring and handover','Pemantauan dan serah terima')}${note('QC and review reference','Catatan penelaahan')}
${[...notes].map(([key, value]) => `<dl>${line(key, value)}</dl>`).join('')}
<small>Ditelaah: ${escape(report.reviewed.join(' · ') || '—')}</small></section>
</main><script type="application/json" id="titan-report-manifest">${embeddedManifest}</script></body></html>`;
}

const api = { manifestFor, renderReport };
if (typeof module !== 'undefined' && module.exports) module.exports = api;
else root.TitanShiftReport = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);

function setupShiftReport(snapshot) {
    const el=id=>document.getElementById(id), status=el('shift-report-status'), evidence=TitanReportEvidence;
    const key='titan:wawp:report-period:v2', lifetime=12*3600000;
    let frozen=null;
    const getPeriod=()=>evidence.period(el('report-period-start').value,el('report-period-end').value);
    const invalidate=()=>{frozen=null;el('shift-export-manifest').disabled=true;el('report-inline-preview').hidden=true;status.textContent='';};
    function setPreset(){const t=Date.now(),v=el('report-period-preset').value;if(v==='custom')return;const [a,b]=v==='past12'?[-12,0]:v==='next12'?[0,12]:[-6,12];el('report-period-start').value=evidence.local(t+a*3600000);el('report-period-end').value=evidence.local(t+b*3600000);}
    function save(){try{sessionStorage.setItem(key,JSON.stringify({at:Date.now(),preset:el('report-period-preset').value,start:el('report-period-start').value,end:el('report-period-end').value,visualization:el('report-visualization').value}));}catch(_){}}
    setPreset();
    try{
      const saved=JSON.parse(sessionStorage.getItem(key)||sessionStorage.getItem('titan:wawp:report-period:v1'));
      if(saved&&Date.now()>=saved.at&&Date.now()-saved.at<lifetime&&evidence.period(saved.start,saved.end)){el('report-period-preset').value=saved.preset;el('report-period-start').value=saved.start;el('report-period-end').value=saved.end;if(['none','rain','wind','gust','temp'].includes(saved.visualization))el('report-visualization').value=saved.visualization;}
      sessionStorage.removeItem('titan:wawp:report-charts:v1');sessionStorage.removeItem('titan:wawp:report-period:v1');
    }catch(_){}
    el('report-period-preset').onchange=()=>{setPreset();save();invalidate();};
    for(const id of ['report-period-start','report-period-end'])el(id).onchange=()=>{el('report-period-preset').value='custom';save();invalidate();};
    el('report-visualization').onchange=()=>{save();invalidate();};
    document.querySelector('.shift-notes').addEventListener('input',e=>{if(e.target.id?.startsWith('shift-'))invalidate();});
    document.querySelector('.shift-notes').addEventListener('change',e=>{if(e.target.id?.startsWith('shift-'))invalidate();});
    function download(content,mime,name,preview=false){
      const url=URL.createObjectURL(new Blob([content],{type:mime})),a=document.createElement('a');a.href=url;
      if(preview){a.target='_blank';a.rel='noopener';}else a.download=name;
      a.click();setTimeout(()=>URL.revokeObjectURL(url),60000);
    }
    function makeReport(){
      const period=getPeriod();if(!period){status.textContent='Select a valid WITA review period.';return null;}
      const created=Date.now(),id='WAWP-analysis-'+new Date(created).toISOString().replace(/[:.]/g,'-');
      return {id,created,...snapshot(created,period),period,visualization:el('report-visualization').value};
    }
    el('shift-preview-report').onclick=()=>{
      const report=makeReport();if(!report)return;
      frozen=report;const frame=el('report-inline-preview');frame.srcdoc=TitanShiftReport.renderReport(report);frame.hidden=false;
      el('shift-export-manifest').disabled=false;status.textContent='Preview frozen. Download uses this exact snapshot; refresh preview for newer data.';
    };
    el('shift-print-report').onclick=()=>{
      if(!frozen){frozen=makeReport();if(!frozen)return;}
      download(TitanShiftReport.renderReport(frozen),'text/html;charset=utf-8',frozen.id+'.html',true);el('shift-export-manifest').disabled=false;
    };
    el('shift-export').onclick=()=>{
      if(!frozen){frozen=makeReport();if(!frozen)return;}
      download(TitanShiftReport.renderReport(frozen),'text/html;charset=utf-8',frozen.id+'.html');
      el('shift-export-manifest').disabled=false;status.textContent='Brief report downloaded.';
    };
    el('shift-export-manifest').onclick=()=>{if(frozen)download(JSON.stringify(TitanShiftReport.manifestFor(frozen),null,2),'application/json',frozen.id+'.json');};
    return {clear(){invalidate();el('report-period-preset').value='shift';el('report-visualization').value='none';setPreset();try{sessionStorage.removeItem(key);}catch(_){}}};
}
