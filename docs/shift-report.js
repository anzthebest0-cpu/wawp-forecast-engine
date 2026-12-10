/* Compact browser-local shift report. No image attachment storage. */
(function(root){
'use strict';

const escape = value => String(value ?? '').replace(/[&<>"']/g, char => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
})[char]);
const iso = value => Number.isFinite(value) ? new Date(value).toISOString() : null;
const pretty = (value, offset, zone) => Number.isFinite(value) ? `${new Date(value + offset * 3600000).toISOString().slice(0, 16).replace('T', ' ')} ${zone}` : '—';
const reference = typeof module !== 'undefined' && module.exports ? require('./forecast-reference.js') : root.TitanForecastReference;
const evidence = typeof module !== 'undefined' && module.exports ? require('./report-evidence.js') : root.TitanReportEvidence;
const library = typeof module !== 'undefined' && module.exports ? require('./report-library.js') : root.TitanReportLibrary;
const meteogram = typeof module !== 'undefined' && module.exports ? require('./report-meteogram.js') : root.TitanReportMeteogram;

// Render emphasis after escaping prose. Original notes and aviation codes stay in the manifest.
const prose = value => escape(value).replace(
    /\b(?:low[- ]level wind shear|wind shear|wind gust|sea breeze|land breeze|nowcast(?:ing)?|Skew[-‑– ]T|outflow boundary|gust front|downburst|microburst|thunderstorm|streamline|hodograph|meteogram|model disagreement|crosswind|tailwind|headwind|squall line|cold pool)\b/gi,
    term => `<em lang="en">${term}</em>`
);
const tafStatuses = new Map([
    ['Awaiting issue time', 'Menunggu waktu terbit TAF.'],
    ['No issued TAF available', 'TAF terbitan WAWP belum tersedia.'],
    ['Latest message NIL · confirm with source', 'TAF terakhir berkode NIL. Periksa sumber aslinya.'],
    ['Conflicting imports · confirm with source', 'Ada dua pesan TAF yang berbeda untuk waktu terbit yang sama. Periksa sumber aslinya.'],
    ['Cancelled for this window', 'TAF untuk rentang waktu ini dibatalkan.'],
    ['Applicable to review time', 'TAF berlaku pada waktu ini.'],
    ['Validity has not started', 'Masa berlaku TAF belum dimulai.'],
    ['Outside validity', 'Waktu ini di luar masa berlaku TAF.'],
    ['Invalid review period', 'Periode analisis tidak valid.'],
    ['Partial TAF coverage in review period — inspect uncovered intervals', 'TAF berlaku pada sebagian periode. Periksa rentang waktu yang belum tercakup.'],
    ['Applicable TAF evidence for review period', 'Seluruh periode analisis tercakup oleh TAF yang berlaku.'],
    ['No issued TAF applicable to review period', 'Tidak ada TAF yang berlaku pada periode analisis.']
]);
const reviewLabels = new Map([
    ['1 · Issued forecast', 'TAF dan prakiraan BMKG'],
    ['2 · Station conditions', 'Pengamatan stasiun'],
    ['3 · Nowcast', 'Nowcast'],
    ['4 · Atmospheric analysis', 'Analisis atmosfer'],
    ['5 · Airport guidance', 'Panduan model di bandara'],
    ['6 · Forecast consistency', 'Perbandingan prakiraan'],
    ['7 · Monitor & report', 'Pemantauan dan laporan']
]);

function observationText(value) {
    return String(value ?? '')
        .replace(/^Report observation time: /, '')
        .replace(/Recent (AWOSnet snapshot|NOAA AWC relay|BMKG Aviation API) report · (\d+) min old|(AWOSnet snapshot|NOAA AWC relay|BMKG Aviation API) report (\d+) min old/g,
            (_, recent, minutes, compactSource, compactMinutes) => `Laporan ${recent || compactSource} · ${minutes || compactMinutes} menit lalu`)
        .replace(/AWOSnet snapshot/g, 'AWOSnet')
        .replace(/NOAA AWC relay/g, 'NOAA AWC')
        .replace(/Recent proxy snapshot · (\d+) min old|AWOS (\d+) min old/g,
            (_, minutes, compactMinutes) => `AWOS · ${minutes || compactMinutes} menit lalu`)
        .replace('Same-time report conflict — check original providers', 'Isi laporan untuk waktu yang sama berbeda. Periksa sumber aslinya.')
        .replace('Historical/stale report — not current', 'Laporan yang diterima sudah tidak mutakhir.')
        .replace(/No (?:recent )?report received/, 'Laporan terbaru belum diterima.')
        .replace('Embedded report rejected:', 'Laporan dari AWOSnet ditolak saat pemeriksaan:')
        .replace('Stale or invalid snapshot — values withheld', 'Data AWOS kedaluwarsa atau tidak valid.')
        .replace('Not connected — awaiting verified snapshot', 'Menunggu data AWOS yang terverifikasi.')
        .replace('Not connected — live AWOSnet is not configured', 'Sumber AWOSnet belum diatur.')
        .replace('AWOSnet proxy unavailable — values withheld', 'Data AWOSnet sedang tidak tersedia.')
        .replace('Not connected', 'Data AWOS belum diterima.');
}

function manifestFor(report) {
    const { sources } = report;
    const mode=evidence.reportMode(report.reportMode),charts=evidence.chartSelection(report.visualizations ?? report.visualization,mode);
    return {
        schema: 'wawp-shift-report-v2', station: 'WAWP', created_utc: iso(report.created),
        report_id: report.id, implementation: 'titan-shift-report-brief-v1',
        review_period: report.period ?? null, report_mode:mode, visual_limit:evidence.visualLimit(mode), visualization:charts[0] || 'none',
        visualizations:charts,
        visual_evidence: library.selectedAssets(report.visualEvidence,charts.length,mode).map(library.snapshotMetadata),
        issued_taf: sources.taf, issued_taf_history: sources.tafHistory ?? [],
        bmkg_aviation_snapshot: sources.airport ?? null,
        observation_snapshot: report.observations,
        bmkg: { adm4: '74.01.18.2002', source: sources.bmkgUrl, analysis_utc: iso(sources.bmkg.analysis),
            retrieved_utc: iso(sources.bmkg.readAt), comparison_slots: sources.bmkg.rows },
        point_guidance: sources.bmkg.point,
        guidance_summary: report.guidance?{...report.guidance,extra_points:(report.guidance.extra_points??[]).filter(p=>charts.includes(p.id)||charts.includes('integrated')&&p.id==='dew')}:null,
        awos_history: charts.some(id=>['awos','integrated'].includes(id))?report.awosHistory??null:null,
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
    const line = (label, value) => `<div><dt>${prose(label)}</dt><dd>${escape(value)}</dd></div>`;
    const note = (key, label) => {
        const value = notes.get(key);
        notes.delete(key);
        return value ? `<p class="analysis"><b>${prose(label)}</b><br>${prose(value)}</p>` : '';
    };
    const tafBlock = (message, label) => message ? `<p><b>${escape(label)}</b> · ${escape(message.kind === 'Routine' ? 'Rutin' : message.kind)} · ${escape(message.source)}</p>
<small>Terbit ${escape(pretty(message.issued, 0, 'UTC'))}${message.start === undefined ? '' : ` · Berlaku ${escape(pretty(message.start, 0, 'UTC'))}–${escape(pretty(message.end, 0, 'UTC'))}`}${message.received_utc ? (message.via_api ? ' · Sumber diperiksa ' : ' · Diimpor ') + escape(evidence.wita(message.received_utc)) : ' · Waktu penerimaan tidak tercatat'}</small><pre>${escape(message.raw)}</pre>` : '';
    const tableRows = sources.bmkg.rows.slice(0,4).map(row => `<tr><td>${escape(pretty(row.valid, 8, 'WITA'))}</td><td>${escape(row.weather || '—')} · ${escape(rounded(row.temperature, '°C'))} · ${escape(rounded(knots(row.wind), 'kt'))} ${escape(row.direction)}</td><td>${row.model ? `${escape(rounded(row.model.temperature, '°C'))} · ${escape(rounded(row.model.wind, 'kt'))} · ${escape(rain(row.model.rain))}` : '—'}</td></tr>`).join('');
    const names=Object.keys(point?.models??{});
    const g=report.guidance;
    const fmt=(v,id)=>Number.isFinite(v)?(id==='rain'?(v>0&&v<.1?'<0.1':Number(v.toFixed(1)).toString()):String(Math.round(v))):'—';
    const range=(values,id)=>values?values.map(v=>fmt(v,id)).join('–'):'—';
    const arcLabel=a=>a?`${Math.round(a.start)%360}°–${Math.round(a.end)%360}° (${Math.round(a.width)}°)`: '—';
    const directionRow=p=>{const c=p.circular_guidance,w=p.widest;return '<tr><td>Arah angin (°)</td><td>'+escape(c?arcLabel(c.arc)+(c.mean===null?' · rerata tidak terdefinisi':' · rerata '+Math.round(c.mean)%360+'°'):'—')+'</td><td>'+escape(w?arcLabel(w.circular.arc)+' · '+evidence.wita(w.valid_utc):'—')+'</td><td>'+p.matched_hours+'/'+g.slots+'</td></tr>';};
    const guidanceRows=g?.points.map(p=>p.circular?directionRow(p):'<tr><td>'+prose(p.id==='gust'?'Wind gust':p.label)+' ('+escape(p.unit)+')</td><td>'+escape(range(p.range,p.id))+(p.peak?' · puncak '+escape(evidence.wita(p.peak.valid_utc)):'')+'</td><td>'+(p.widest?escape(range([p.widest.min,p.widest.max],p.id))+' · '+escape(evidence.wita(p.widest.valid_utc)):'—')+'</td><td>'+p.matched_hours+'/'+g.slots+'</td></tr>').join('')||'';
    const applicable=sources.taf.applicable??(active?[active]:[]);
    const duplicate=latest&&applicable.some(m=>m.raw===latest.raw&&m.issued===latest.issued);
    const chartNames={rain:'Hujan per jam',wind:'Kecepatan angin',dir:'Arah angin',gust:'Wind gust',temp:'Suhu udara',dew:'Titik embun',spread:'Selisih suhu dan titik embun',rh:'Kelembapan relatif model',pressure:'Tekanan model','cloud-low':'Tutupan awan rendah','cloud-mid':'Tutupan awan menengah','cloud-high':'Tutupan awan tinggi',awos:'Meteogram AWOS',integrated:'Meteogram pengamatan dan panduan model'};
    const mode=evidence.reportMode(report.reportMode),charts=evidence.chartSelection(report.visualizations ?? report.visualization,mode);
    const unavailable=id=>'<p class="chart-unavailable">'+prose(chartNames[id])+': data belum tersedia pada periode ini.</p>';
    const visualization=charts.filter(id=>id!=='awos').map(id=>(id==='integrated'?meteogram.render(report,id):evidence.visualization(g,id))||unavailable(id)).join('');
    const awosFigure=charts.includes('awos')?meteogram.render(report,'awos')||unavailable('awos'):'';
    const assets=library.selectedAssets(report.visualEvidence,charts.length,mode);
    const externalFigure=a=>'<figure class="report-native-evidence"><img src="'+escape(a.image)+'" alt="'+escape(a.title)+'"><figcaption>'+prose(a.title)+' · '+escape(a.source)+'<br>'+escape(a.retrieval==='provider_fetch'?'Gambar diambil dari URL penyedia.':'Berkas dari prakirawan; asal berkas tidak diverifikasi otomatis.')+'<br>'+escape(a.kind==='satellite'?'Waktu tercetak: '+a.printed_source_time+' '+a.printed_zone+' ('+evidence.wita(a.source_time_utc)+')':'Periode tercetak: '+a.printed_period)+' · diperiksa oleh prakirawan, bukan verifikasi otomatis.'+(a.kind==='satellite'&&!library.current(a,report.created)?'<br>Gambar sudah melewati batas usia saat laporan dibuat; bukti tinjauan sebelumnya.':'')+(a.kind==='upperair'?'<br>Tanggal direktori: '+escape(a.directory_date)+'; bukan waktu observasi.':'')+'<br>Gambar disalin '+escape(evidence.wita(a.captured_utc))+(a.caption?'<br>Catatan prakirawan: '+prose(a.caption):'')+'<br>'+escape(a.description)+'</figcaption></figure>';
    const observedEvidence=assets.filter(a=>a.kind==='satellite').map(externalFigure).join('');
    const aviationEvidence=assets.filter(a=>a.kind==='aviation').map(externalFigure).join('');
    const atmosphericEvidence=assets.filter(a=>['atmosphere','upperair'].includes(a.kind)).map(externalFigure).join('');
    const visualEvidence=assets.filter(a=>['spatial','skewt'].includes(a.kind)).map(a=>'<figure class="report-native-evidence"><img src="'+escape(a.image)+'" alt="'+escape(a.title+' · '+a.model)+'"><figcaption>'+prose(a.title)+' · '+escape(a.model+' · '+a.domain)+'<br>'+escape(a.source)+'<br>Inisialisasi '+escape(evidence.wita(a.init_utc))+' · Berlaku '+escape(evidence.wita(a.valid_utc))+(a.window_utc&&a.window_utc[0]!==a.window_utc[1]?'<br>Periode akumulasi '+escape(evidence.wita(a.window_utc[0]))+' – '+escape(evidence.wita(a.window_utc[1])):'')+(a.kind==='skewt'?'<br>Titik grid '+escape(a.grid_lat+'°, '+a.grid_lon+'°'):'')+(a.caption?'<br>Catatan prakirawan: '+prose(a.caption):'')+'<br>Gambar disalin '+escape(evidence.wita(a.captured_utc))+(library.current(a,report.created)?'':' · Sumber telah kedaluwarsa saat laporan dibuat; bukti tinjauan sebelumnya.')+'</figcaption></figure>').join('');
    const embeddedManifest = JSON.stringify(manifestFor(report)).replaceAll('<', '\\u003c');
    return `<!doctype html><html lang="id"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>${escape(report.id)}</title>
<style>
*{box-sizing:border-box}body{margin:0 auto;max-width:900px;padding:22px;color:#172b3c;background:#fff;font:14px/1.38 system-ui,sans-serif}header{border-bottom:2px solid #245679;margin-bottom:12px;padding:0 0 10px}h1{font-size:1.55rem;margin:0;color:#173d5b}h2{font-size:1.08rem;border-bottom:1px solid #cedbe5;margin:12px 0 5px;padding-bottom:4px;break-after:avoid}p{margin:5px 0}small,figcaption{color:#445a6c}a{color:#1b5b88}.analysis,pre{white-space:pre-wrap;overflow-wrap:anywhere}.analysis{margin:7px 0 10px}pre{background:#edf4f8;padding:8px;font:12px/1.4 ui-monospace,monospace}dl{display:grid;grid-template-columns:1fr 1fr;gap:5px 14px;margin:6px 0}dt{font-weight:650}dd{margin:0;white-space:pre-wrap;overflow-wrap:anywhere}table{border-collapse:collapse;width:100%;font-size:.89em;table-layout:fixed;overflow-wrap:anywhere}th,td{padding:5px 7px;border-bottom:1px solid #cedbe5;text-align:left}th{background:#eef4f8}caption{text-align:left;font-weight:bold;margin-bottom:4px}figure{margin:6px 0;break-inside:avoid;min-width:0}figure svg{display:block;width:100%;max-height:52mm}.report-meteogram svg{max-height:95mm}.report-native-evidence img{display:block;max-width:100%;max-height:155mm;width:auto;height:auto;object-fit:contain;margin:0 auto}figcaption{font-size:.82em;overflow-wrap:anywhere}button{float:right;font:inherit;padding:5px 10px}tr,dl>div,pre{break-inside:avoid}@media(max-width:530px){body{padding:12px}dl{grid-template-columns:1fr}}@media print{@page{size:A4;margin:13mm}body{padding:0;max-width:none;font-size:10pt;line-height:1.38}button{display:none}header{break-inside:avoid}h2,h3,caption{break-after:avoid}thead{display:table-header-group}tfoot{display:table-footer-group}table{break-inside:auto}tr,figure{break-inside:avoid;page-break-inside:avoid}figure svg{max-height:52mm}.report-meteogram svg{max-height:95mm}p,li,dd{orphans:3;widows:3}p.analysis{break-inside:auto}dl{display:block}dl>div{margin:0 0 5px}pre{break-inside:auto;overflow:visible;white-space:pre-wrap}a{overflow-wrap:anywhere}}
</style><body class="wawp-report"><header><button type="button" onclick="window.print()">Cetak atau simpan PDF</button><h1>Laporan Analisis Cuaca WAWP</h1><p>Stasiun Meteorologi Sangia Nibandera</p><small>Jenis laporan: ${escape(({ringkas:'Ringkas',lengkap:'Lengkap',khusus:'Khusus'})[mode])} · ${charts.length+assets.length} visual terpilih</small><br><small>Disusun ${escape(pretty(report.created, 8, 'WITA'))} · ${escape(pretty(report.created, 0, 'UTC'))} · ${escape(report.id)}</small>
${report.period ? '<p><b>Periode analisis</b> · '+escape(evidence.wita(report.period.start_utc))+' – '+escape(evidence.wita(report.period.end_utc))+'</p>':''}${note('Review period','Catatan periode analisis')}</header>
<main><section><h2>1. Diagnosis atmosfer</h2>
${note('Atmospheric drivers','Kondisi atmosfer dan pemicu cuaca') || '<p>Catatan diagnosis belum diisi.</p>'}
${visualEvidence}${atmosphericEvidence}
</section>
<section><h2>2. Pengamatan terakhir dan <em lang="en">nowcast</em></h2>
<dl>${line('Waktu METAR / SPECI', observationText(observations.metarTime))}${line('Waktu data AWOS', observations.awosTime)}${line('Angin AWOS', observations.wind)}${line('Suhu / titik embun', observations.temperature)}</dl>
<pre>${escape(observations.metar)}</pre>
<dl>${line('Jarak pandang', observations.visibility)}${line('Cuaca', observations.weather)}${line('Awan', observations.sky)}${line('QNH', observations.qnh)}</dl>
<small>${escape(observationText(observations.status || observations.metarStatus))}</small>
<p><small>Data pengamatan yang tersedia saat laporan disusun.</small></p>${note('Observation evidence','Perubahan cuaca yang teramati')}${note('Nowcast','Catatan nowcast')}${observedEvidence}${awosFigure}</section>
<section><h2>3. Panduan model untuk WAWP</h2>
${point ? '<p>Panduan WAWP per '+escape(evidence.wita(point.as_of_utc))+' · '+escape(names.join(', ')||'daftar model tidak tersedia')+'. '+(point.provider_initialization_available?'Waktu inisialisasi tiap model tercatat dalam berkas JSON.':'Waktu inisialisasi model belum tercatat.')+'</p>':'<p>Panduan model WAWP yang masih berlaku belum tersedia.</p>'}
${g ? '<p>Cakupan panduan pada periode analisis · '+escape(evidence.wita(g.valid_start_utc))+' – '+escape(evidence.wita(g.valid_end_utc))+' ('+g.slots+' jam prakiraan).</p><table><thead><tr><th>Parameter</th><th>Rentang panduan TITAN</th><th>Rentang terlebar pada jam yang sama</th><th>Jam dengan ≥2 model</th></tr></thead><tbody>'+guidanceRows+'</tbody></table><small>Rentang bukan peluang kejadian. Untuk arah angin, rentang adalah busur terkecil yang mencakup seluruh arah; rerata dihitung secara sirkular. Arah saat angin tenang atau data kecepatan tidak tersedia dikeluarkan. Tanda — berarti data tidak tersedia.'+(g.member_status==='unavailable / mismatched snapshot'?' Data tiap model yang sesuai belum tersedia.':'')+'</small>':'<p>Panduan model WAWP belum mencakup periode yang dipilih.</p>'}
${visualization}
</section>
<section><h2>4. TAF WAWP dan prakiraan Tanggetada</h2><p>${escape(tafStatuses.get(sources.taf.status) ?? sources.taf.status)}</p>
${tafBlock(latest, duplicate?'TAF terbaru yang diterima · berlaku dalam periode':'TAF terbaru yang diterima')}${applicable.filter(m=>!latest||m.raw!==latest.raw||m.issued!==latest.issued).map(m=>tafBlock(m,'TAF yang berlaku dalam periode')).join('')}
${sources.taf.segments?.length ? '<p><b>Masa berlaku TAF dalam periode analisis</b></p><ul>'+sources.taf.segments.map(s=>'<li>'+escape(evidence.wita(s.start_utc))+' – '+escape(evidence.wita(s.end_utc))+' · '+escape(tafStatuses.get(s.status) ?? s.status)+'</li>').join('')+'</ul>':''}
${note('Issued TAF and warnings','Catatan TAF dan peringatan')}
<p><a href="${escape(sources.bmkgPage)}">BMKG Desa Tanggetada</a> · Diperbarui ${escape(pretty(sources.bmkg.analysis, 8, 'WITA'))}</p>
${tableRows ? `<table><caption>Prakiraan Tanggetada dan panduan WAWP pada jam yang sama</caption><thead><tr><th>Waktu berlaku (WITA)</th><th>BMKG Desa Tanggetada</th><th>Panduan model WAWP</th></tr></thead><tbody>${tableRows}</tbody></table><small>Kecepatan angin dalam kt. Angka hujan TITAN adalah akumulasi per jam. Tabel menampilkan hingga empat waktu prakiraan pertama.</small>` : '<p>Prakiraan Tanggetada untuk perbandingan belum tersedia.</p>'}
${note('Forecast consistency','Perbandingan TAF, pengamatan, dan panduan model')}${aviationEvidence}</section>
<section><h2>5. Kesimpulan prakirawan dan tindak lanjut</h2>
${note('Forecaster synthesis','Perkiraan cuaca di WAWP') || '<p>Kesimpulan prakirawan belum diisi.</p>'}
${note('Uncertainty','Ketidakpastian')}${note('Monitoring and handover','Hal yang perlu dipantau dan catatan serah terima')}${note('QC and review reference','Catatan pemeriksaan data')}
${[...notes].map(([key, value]) => `<dl>${line(key==='Prior preparation notes'?'Catatan persiapan sebelumnya':key, value)}</dl>`).join('')}
<small>Bagian yang sudah diperiksa · ${prose(report.reviewed.map(item=>reviewLabels.get(item)??item).join(' · ') || '—')}</small></section>
</main><script type="application/json" id="titan-report-manifest">${embeddedManifest}</script></body></html>`;
}

const api = { manifestFor, renderReport };
if (typeof module !== 'undefined' && module.exports) module.exports = api;
else root.TitanShiftReport = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);

function setupShiftReport(snapshot) {
    const el=id=>document.getElementById(id), status=el('shift-report-status'), evidence=TitanReportEvidence;
    const key='titan:wawp:report-period:v2', lifetime=12*3600000;
    let frozen=null, libraryPicker=null,mode='ringkas';
    const modeSelect=el('report-mode');
    const limit=()=>evidence.visualLimit(mode);
    const getPeriod=()=>evidence.period(el('report-period-start').value,el('report-period-end').value);
    const frame=el('report-inline-preview'), picker=el('report-visualization');
    const boxes=()=>[...picker.querySelectorAll('input[type=checkbox]')];
    const selected=()=>evidence.chartSelection(boxes().filter(b=>b.checked).map(b=>b.value),mode);
    const total=()=>selected().length+(libraryPicker?.assets().length??0);
    function syncPicker(){const n=total();boxes().forEach(b=>{b.disabled=n>=limit()&&!b.checked;});el('report-chart-count').textContent=n+'/'+limit()+' dipilih';modeSelect.value=mode;libraryPicker?.sync();}
    function setCharts(value){const ids=evidence.chartSelection(value,mode);boxes().forEach(b=>{b.checked=ids.includes(b.value);});syncPicker();}
    const invalidate=(message='')=>{frozen=null;el('shift-export-manifest').disabled=true;frame.hidden=true;status.textContent=message;};
    const draftChanged=()=>invalidate(frozen?'Draf berubah. Klik Pratinjau untuk memperbarui laporan.':'');
    function setPreset(){const t=Date.now(),v=el('report-period-preset').value;if(v==='custom')return;const [a,b]=v==='past12'?[-12,0]:v==='next12'?[0,12]:[-6,12];el('report-period-start').value=evidence.local(t+a*3600000);el('report-period-end').value=evidence.local(t+b*3600000);}
    function save(){try{sessionStorage.setItem(key,JSON.stringify({at:Date.now(),preset:el('report-period-preset').value,start:el('report-period-start').value,end:el('report-period-end').value,reportMode:mode,visualizations:selected()}));}catch(_){}}
    setPreset();
    try{
      const saved=JSON.parse(sessionStorage.getItem(key)||sessionStorage.getItem('titan:wawp:report-period:v1'));
      if(saved&&Date.now()>=saved.at&&Date.now()-saved.at<lifetime&&evidence.period(saved.start,saved.end)){el('report-period-preset').value=saved.preset;el('report-period-start').value=saved.start;el('report-period-end').value=saved.end;mode=evidence.reportMode(saved.reportMode);setCharts(saved.visualizations ?? saved.visualization);}
      sessionStorage.removeItem('titan:wawp:report-charts:v1');sessionStorage.removeItem('titan:wawp:report-period:v1');
    }catch(_){}
    el('report-period-preset').onchange=()=>{setPreset();save();invalidate();};
    for(const id of ['report-period-start','report-period-end'])el(id).onchange=()=>{el('report-period-preset').value='custom';save();invalidate();};
    libraryPicker=setupReportLibrary(()=>{syncPicker();refreshPreview();},()=>limit()-total());
    const awosButton=el('report-refresh-awos'),awosStatus=el('report-awos-status');
    awosButton.onclick=async()=>{awosButton.disabled=true;awosStatus.textContent='Mengambil riwayat AWOS…';try{if(typeof refreshReportAwos!=='function')throw Error('Sumber belum siap');const n=await refreshReportAwos();awosStatus.textContent=n+' sampel tervalidasi dalam cache 24 jam.';refreshPreview();}catch(e){awosStatus.textContent='Riwayat AWOS tidak tersedia: '+e.message;}finally{awosButton.disabled=false;}};
    modeSelect.onchange=()=>{const next=evidence.reportMode(modeSelect.value),cap=evidence.visualLimit(next);if(total()>cap){modeSelect.value=mode;status.textContent='Hapus '+(total()-cap)+' pilihan visual sebelum beralih ke jenis laporan ini.';return;}mode=next;syncPicker();save();refreshPreview();};
    syncPicker();picker.addEventListener('change',()=>{syncPicker();save();refreshPreview();});
    const notesPanel=document.querySelector('.shift-notes');
    notesPanel.addEventListener('input',e=>{if(e.target.id?.startsWith('shift-'))draftChanged();});
    notesPanel.addEventListener('change',e=>{if(e.target.id?.startsWith('shift-')&&frozen)draftChanged();});
    // Moving the iframe between the workflow and dialog can recreate its browsing context.
    notesPanel.addEventListener('titan-report-open',()=>{if(frozen&&!frame.hidden)frame.srcdoc=TitanShiftReport.renderReport(frozen);});
    function download(content,mime,name,preview=false){
      const url=URL.createObjectURL(new Blob([content],{type:mime})),a=document.createElement('a');a.href=url;
      if(preview){a.target='_blank';a.rel='noopener';}else a.download=name;
      a.click();setTimeout(()=>URL.revokeObjectURL(url),60000);
    }
    function makeReport(){
      const period=getPeriod();if(!period){status.textContent='Periksa waktu mulai dan selesai (WITA).';return null;}
      const created=Date.now(),id='WAWP-analysis-'+new Date(created).toISOString().replace(/[:.]/g,'-');
      return {id,created,...snapshot(created,period),period,reportMode:mode,visualizations:selected(),visualEvidence:libraryPicker.assets()};
    }
    function refreshPreview(){
      try{
        const report=makeReport();if(!report){invalidate(status.textContent);return;}
        const html=TitanShiftReport.renderReport(report);
        frame.srcdoc=html;frame.hidden=false;frozen=report;
        el('shift-export-manifest').disabled=false;status.textContent='Unduhan mengikuti pratinjau ini. Buat pratinjau baru untuk mengambil data terbaru.';
      }catch(error){console.error('Shift report preview:',error);invalidate('Pratinjau gagal dibuat. Klik Pratinjau untuk mencoba lagi.');}
    }
    el('shift-preview-report').onclick=refreshPreview;
    el('shift-print-report').onclick=()=>{
      if(!frozen){frozen=makeReport();if(!frozen)return;}
      download(TitanShiftReport.renderReport(frozen),'text/html;charset=utf-8',frozen.id+'.html',true);el('shift-export-manifest').disabled=false;
    };
    el('shift-export').onclick=()=>{
      if(!frozen){frozen=makeReport();if(!frozen)return;}
      download(TitanShiftReport.renderReport(frozen),'text/html;charset=utf-8',frozen.id+'.html');
      el('shift-export-manifest').disabled=false;status.textContent='Laporan diunduh.';
    };
    el('shift-export-manifest').onclick=()=>{if(frozen)download(JSON.stringify(TitanShiftReport.manifestFor(frozen),null,2),'application/json',frozen.id+'.json');};
    return {clear(){invalidate();el('report-period-preset').value='shift';libraryPicker.clear();mode='ringkas';setCharts([]);setPreset();try{sessionStorage.removeItem(key);}catch(_){}}};
}
