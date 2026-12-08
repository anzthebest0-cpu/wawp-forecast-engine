/* Browser-local report snapshots. Charts use the exact displayed product. */
(function(root){
'use strict';

const escape = value => String(value ?? '').replace(/[&<>"']/g, char => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
})[char]);
const imagePattern = /^data:image\/(?:png|webp|jpeg);base64,[a-zA-Z0-9+/]+={0,2}$/;
const iso = value => Number.isFinite(value) ? new Date(value).toISOString() : null;
const pretty = (value, offset, zone) => Number.isFinite(value) ? `${new Date(value + offset * 3600000).toISOString().slice(0, 16).replace('T', ' ')} ${zone}` : '—';
const utc = value => pretty(Date.parse(value), 0, 'UTC');
const reference = typeof module !== 'undefined' && module.exports ? require('./forecast-reference.js') : root.TitanForecastReference;
const evidence = typeof module !== 'undefined' && module.exports ? require('./report-evidence.js') : root.TitanReportEvidence;
const section = c => c.section || (c.point ? 'guidance' : 'diagnosis');
const orderCharts = charts => [...charts].sort((a,b) => ['diagnosis','observations','guidance'].indexOf(section(a))-['diagnosis','observations','guidance'].indexOf(section(b)));

function manifestFor(report) {
    const { sources, charts } = report;
    return {
        schema: 'wawp-shift-report-v2', station: 'WAWP', created_utc: iso(report.created),
        report_id: report.id, implementation: 'titan-shift-report-v2',
        review_period: report.period ?? null, figure_layout: report.layout || 'single',
        issued_taf: sources.taf, issued_taf_history: sources.tafHistory ?? [],
        observation_snapshot: report.observations,
        bmkg: { adm4: '74.01.18.2002', source: sources.bmkgUrl, analysis_utc: iso(sources.bmkg.analysis),
            retrieved_utc: iso(sources.bmkg.readAt), comparison_slots: sources.bmkg.rows },
        point_guidance: sources.bmkg.point,
        charts: orderCharts(charts).map(({ image, series, lo, hi, ...metadata }, index) => ({ ...metadata, figure_number:index+1 })),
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
<small>Terbit ${escape(pretty(message.issued, 0, 'UTC'))}${message.start === undefined ? '' : ` · Berlaku ${escape(pretty(message.start, 0, 'UTC'))}–${escape(pretty(message.end, 0, 'UTC'))}`}${message.received_utc ? ' · Imported '+escape(evidence.wita(message.received_utc)) : ' · Receipt time unknown'}</small><pre>${escape(message.raw)}</pre>` : '';
    const tableRows = sources.bmkg.rows.map(row => `<tr><td>${escape(pretty(row.valid, 8, 'WITA'))}</td><td>${escape(row.weather || '—')} · ${escape(rounded(row.temperature, '°C'))} · ${escape(rounded(knots(row.wind), 'kt'))} ${escape(row.direction)}</td><td>${row.model ? `${escape(rounded(row.model.temperature, '°C'))} · ${escape(rounded(row.model.wind, 'kt'))} · ${escape(rain(row.model.rain))}` : '—'}</td></tr>`).join('');
    const models = Object.entries(point?.models ?? {}).map(([name, model]) =>
        `<tr><td>${escape(name)}</td><td>${escape(utc(model?.scraped_at_utc))}</td><td>${escape(point.provider_initialization_available ? utc(model?.provider_run_init_utc) : '—')}</td></tr>`).join('');
    const chartOrder = orderCharts(report.charts.filter(chart => imagePattern.test(chart.image)));
    const figures = target => {
        const selected = chartOrder.filter(chart => section(chart) === target);
        const layout = report.layout || 'single';
        const content = selected.map((chart,i) => {
            const warnings = layout !== 'single' && i ? evidence.comparison(selected[i-1],chart,layout==='sequence') : [];
            const outside = report.period && !evidence.overlaps(chart,report.period);
            return `<figure><img src="${chart.image}" alt="${escape(chart.title)}"><figcaption><b>Gambar ${chartOrder.indexOf(chart) + 1}. ${escape(chart.title)}</b><br>${escape(evidence.metadata(chart))}<br>${escape(chart.context)} · Diambil ${escape(pretty(chart.captured, 0, 'UTC'))}${chart.caption ? '<p>'+escape(chart.caption)+'</p>' : ''}${outside ? '<p class="figure-warning">Outside review period or unverified time.</p>':''}${warnings.length ? '<p class="figure-warning">Comparison caution: '+escape(warnings.join('; '))+'</p>':''}</figcaption></figure>`;
        }).join('');
        return content ? '<div class="figures '+(layout==='side'?'side':layout==='sequence'?'sequence':'single')+'">'+content+'</div>' : '';
    };
    const atmosphericFigures = figures('diagnosis');
    const observationFigures = figures('observations');
    const pointFigures = figures('guidance');
    const embeddedManifest = JSON.stringify(manifestFor(report)).replaceAll('<', '\\u003c');
    return `<!doctype html><html lang="id"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>${escape(report.id)}</title>
<style>
*{box-sizing:border-box}body{margin:0 auto;max-width:900px;padding:22px;color:#172b3c;background:#fff;font:15px/1.5 Georgia,serif}header{border-bottom:2px solid #245679;margin-bottom:12px;padding:0 0 10px}h1{font-size:1.55rem;margin:0;color:#173d5b}h2{font-size:1.08rem;border-bottom:1px solid #cedbe5;margin:18px 0 7px;padding-bottom:4px;break-after:avoid}p{margin:5px 0}small,figcaption{color:#445a6c}a{color:#1b5b88}.analysis,pre{white-space:pre-wrap;overflow-wrap:anywhere}.analysis{margin:7px 0 10px}pre{background:#edf4f8;padding:8px;font:12px/1.4 ui-monospace,monospace}dl{display:grid;grid-template-columns:1fr 1fr;gap:5px 14px;margin:6px 0}dt{font-weight:650}dd{margin:0;white-space:pre-wrap;overflow-wrap:anywhere}table{border-collapse:collapse;width:100%;font-size:.89em}th,td{padding:5px 7px;border-bottom:1px solid #cedbe5;text-align:left}th{background:#eef4f8}caption{text-align:left;font-weight:bold;margin-bottom:4px}figure{margin:9px 0 18px;break-inside:avoid;min-width:0}.figures.side{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}.figure-warning{color:#8b3908;font-weight:bold}.figures.sequence figure{border-left:3px solid #cedbe5;padding-left:8px}@media(max-width:530px){.figures.side{grid-template-columns:1fr}}figure img{display:block;width:auto;max-width:100%;max-height:155mm;object-fit:contain;margin:6px auto}figcaption{overflow-wrap:anywhere}button{float:right;font:inherit;padding:5px 10px}tr,dl>div,pre{break-inside:avoid}@media(max-width:530px){body{padding:12px}dl{grid-template-columns:1fr}}@media print{@page{size:A4;margin:13mm}body{padding:0;max-width:none;font-size:11pt}button{display:none}}
</style><body class="wawp-report"><header><button type="button" onclick="window.print()">Cetak / Simpan PDF</button><h1>Laporan Analisis Cuaca WAWP</h1><p>Stasiun Meteorologi Sangia Nibandera</p><small>Dibuat ${escape(pretty(report.created, 8, 'WITA'))} · ${escape(pretty(report.created, 0, 'UTC'))} · ${escape(report.id)}</small>
${report.period ? '<p><b>Periode analisis:</b> '+escape(evidence.wita(report.period.start_utc))+' – '+escape(evidence.wita(report.period.end_utc))+'</p>':''}${note('Review period','Catatan periode analisis')}</header>
<main><section><h2>1. Diagnosis atmosfer</h2>
${note('Atmospheric drivers','Pola regional, kelembapan, stabilitas, dan pemicu lokal','[Uraikan bagaimana kondisi atmosfer mendukung atau membatasi perkembangan cuaca di WAWP.]')}
${atmosphericFigures || '<p>Grafik diagnosis belum dipilih.</p>'}</section>
<section><h2>2. Pengamatan terakhir dan nowcast</h2>
<dl>${line('METAR / SPECI', observations.metarTime)}${line('AWOS', observations.awosTime)}${line('Angin AWOS', observations.wind)}${line('Suhu / titik embun', observations.temperature)}</dl>
<pre>${escape(observations.metar)}</pre>
<dl>${line('Jarak pandang', observations.visibility)}${line('Cuaca', observations.weather)}${line('Awan', observations.sky)}${line('QNH', observations.qnh)}</dl>
<small>${escape(observations.status)}</small>
<p><small>Snapshot pengamatan terakhir pada saat pembuatan; bukan rekonstruksi historis.</small></p>${observationFigures}${note('Observation evidence','Perubahan yang teramati')}${note('Nowcast','Perkembangan jangka pendek')}</section>
<section><h2>3. Panduan model terkini</h2>
${point ? `<p>Panduan titik WAWP, snapshot ${escape(utc(point.as_of_utc))}. Berlaku ${escape(utc(point.valid_start_utc))}–${escape(utc(point.valid_end_utc))}.</p>
${models ? `<table><caption>Tabel 1. Sumber panduan titik WAWP</caption><thead><tr><th>Model</th><th>Diambil pada</th><th>Inisialisasi penyedia</th></tr></thead><tbody>${models}</tbody></table>` : ''}
${point.provider_initialization_available ? '' : '<p><small>Waktu inisialisasi penyedia belum tersedia untuk panduan titik. Tanggal pengambilan ditampilkan pada tabel.</small></p>'}` : '<p>Panduan titik WAWP yang masih berlaku belum tersedia.</p>'}
${pointFigures}</section>
<section><h2>4. TAF terakhir dan pembanding</h2><p>${escape(sources.taf.status)}</p>
${tafBlock(latest, 'TAF terakhir diterima')}${sources.taf.applicable?.length ? sources.taf.applicable.map(m=>tafBlock(m,'TAF applicable within review period')).join('') : active && latest?.raw !== active.raw ? tafBlock(active, 'TAF yang berlaku saat analisis') : ''}
${sources.taf.segments?.length ? '<p><b>Coverage within review period</b></p><ul>'+sources.taf.segments.map(s=>'<li>'+escape(evidence.wita(s.start_utc))+' – '+escape(evidence.wita(s.end_utc))+' · '+escape(s.status)+'</li>').join('')+'</ul>':''}
${note('Issued TAF and warnings','Catatan TAF dan peringatan')}
<p><a href="${escape(sources.bmkgPage)}">BMKG Desa Tanggetada</a> · Diperbarui ${escape(pretty(sources.bmkg.analysis, 8, 'WITA'))}</p>
${tableRows ? `<table><caption>Tabel ${models ? 2 : 1}. Perbandingan pada jam valid yang sama</caption><thead><tr><th>Valid WITA</th><th>BMKG Desa Tanggetada</th><th>Panduan titik WAWP</th></tr></thead><tbody>${tableRows}</tbody></table><small>Angin dalam knot. Hujan TITAN per jam keluaran.</small>` : '<p>Slot perbandingan Tanggetada belum tersedia.</p>'}
${note('Forecast consistency','Kesesuaian TAF, pengamatan, dan panduan')}</section>
<section><h2>5. Analisis forecaster dan pemantauan</h2>
${note('Forecaster synthesis','Sintesis', '[Hubungkan pemicu, pengamatan, dan panduan. Tulis kondisi yang paling mungkin, jendela waktu, dan tingkat keyakinan di WAWP.]')}
${note('Uncertainty','Ketidakpastian')}${note('Monitoring and handover','Pemantauan dan serah terima')}${note('QC and review reference','Catatan penelaahan')}
${[...notes].map(([key, value]) => `<dl>${line(key, value)}</dl>`).join('')}
<small>Ditelaah: ${escape(report.reviewed.join(' · ') || '—')}</small></section>
</main><script type="application/json" id="titan-report-manifest">${embeddedManifest}</script></body></html>`;
}

const api = { manifestFor, renderReport, imagePattern, orderCharts };
if (typeof module !== 'undefined' && module.exports) module.exports = api;
else root.TitanShiftReport = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);

function setupShiftReport(snapshot) {
    const el = id => document.getElementById(id);
    const status = el('shift-report-status');
    const mediaKey = 'titan:wawp:report-charts:v1';
    const lifetime = 12 * 3600000;
    const maxImageLength = 8000000;
    const evidence = TitanReportEvidence;
    let frozenReport = null;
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
        if (Array.isArray(saved)) charts = saved.filter(chart =>
            chart && Number.isFinite(chart.captured) && now() >= chart.captured && now() - chart.captured < lifetime &&
            typeof chart.image === 'string' && chart.image.length <= maxImageLength && TitanShiftReport.imagePattern.test(chart.image));
    } catch (_) { /* use an empty chart tray */ }

    function renderCharts() {
        charts = charts.filter(chart => now() - chart.captured < lifetime);
        const list = el('shift-report-charts');
        list.replaceChildren();
        for (const [index, chart] of TitanShiftReport.orderCharts(charts).entries()) {
            const li = text('li', '');
            const img = document.createElement('img'); img.src=chart.image; img.alt=chart.title; img.className='report-thumb'; img.loading='lazy';
            const heading=text('strong', `Gambar ${index+1}. ${chart.title}`);
            const meta=text('small', evidence.metadata(chart));
            const zoom=text('button','Enlarge');zoom.type='button';zoom.onclick=()=>enlarge(chart);
            const caption=document.createElement('textarea'); caption.rows=2; caption.maxLength=600; caption.placeholder='What does this figure support?'; caption.value=chart.caption||''; caption.setAttribute('aria-label','Caption for '+chart.title);
            caption.oninput=()=>{chart.caption=caption.value;saveCharts();invalidate();showSelection();};
            const move=(delta,label)=>{const b=text('button',label);b.type='button';b.onclick=()=>{const ordered=TitanShiftReport.orderCharts(charts),j=ordered.indexOf(chart),k=j+delta;if(k<0||k>=ordered.length||groupOf(ordered[k])!==groupOf(chart))return;[ordered[j],ordered[k]]=[ordered[k],ordered[j]];charts=ordered;saveCharts();invalidate();renderCharts();};return b;};
            li.append(img,heading,meta,zoom,caption,move(-1,'↑ Move earlier'),move(1,'↓ Move later'));
            const button = text('button', 'Remove');
            button.type = 'button';
            button.setAttribute('aria-label', `Remove ${chart.title}`);
            button.onclick = () => { charts = charts.filter(item => item !== chart); saveCharts(); invalidate(); renderCharts(); };
            li.append(button);
            list.append(li);
        }
        el('shift-report-chart-count').textContent = `${charts.length} charts`;
        showSelection();
    }

    function addChart(chart) {
        renderCharts();
        if (!TitanShiftReport.imagePattern.test(chart.image) || chart.image.length > maxImageLength) throw new Error('This chart exceeds the per-chart cache limit.');
        const index = charts.findIndex(existing => existing.id === chart.id);
        if (index >= 0) charts[index] = {...chart, caption:charts[index].caption};
        else charts.push(chart);
        invalidate();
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
            source: 'TITAN model guidance', provider:'TITAN point guidance', kind:'Model guidance', section:'guidance', domain:'WAWP', product:id, unit:({'chart-wind':'kt','chart-rain':'mm','chart-temp':'°C','chart-clouds':'%'})[id], valid_start_utc: start, valid_end_utc: end,
            display_zone: titanPreviewSettings().zone, point: { as_of_utc: manifest.as_of_utc, rows_sha256: manifest.rows_sha256, models: manifest.models } };
    });

    const groupOf=c=>c.section||(c.point?'guidance':'diagnosis');
    const getPeriod=()=>evidence.period(el('report-period-start').value,el('report-period-end').value);
    const invalidate=()=>{frozenReport=null;el('shift-export-manifest').disabled=true;el('report-inline-preview').hidden=true;};
    const periodKey='titan:wawp:report-period:v1';
    const savePeriod=()=>{try{sessionStorage.setItem(periodKey,JSON.stringify({at:now(),preset:el('report-period-preset').value,start:el('report-period-start').value,end:el('report-period-end').value,layout:el('report-layout').value}));}catch(_){} };
    const setPreset=()=>{const t=Date.now(),p=el('report-period-preset').value;if(p==='custom')return;const [a,b]=p==='past12'?[-12,0]:p==='next12'?[0,12]:[-6,12];el('report-period-start').value=evidence.local(t+a*3600000);el('report-period-end').value=evidence.local(t+b*3600000);};
    setPreset();
    try{const saved=JSON.parse(sessionStorage.getItem(periodKey));if(saved&&now()-saved.at>=0&&now()-saved.at<lifetime&&evidence.period(saved.start,saved.end)){el('report-period-preset').value=saved.preset;el('report-period-start').value=saved.start;el('report-period-end').value=saved.end;if(['single','side','sequence'].includes(saved.layout))el('report-layout').value=saved.layout;}}catch(_){}
    let catalog=null, loading=null, page=0, entries=[];
    const picker=el('report-evidence-picker'), grid=el('report-evidence-grid'), pickerStatus=el('report-picker-status');
    const filters=['product','model','domain','valid'].map(k=>el('report-filter-'+k));
    const byId=id=>entries.find(c=>c.id===id);
    const makeButton=(label,fn)=>{const b=text('button',label);b.type='button';b.onclick=fn;return b;};
    function reloadCatalog(){
      if(catalog)return Promise.resolve(catalog);
      if(!loading)loading=new Promise((resolve,reject)=>{const script=document.createElement('script');script.src='./titan/catalog.js';script.onload=()=>{catalog=window.TITAN_CATALOG;if(catalog?.comparisons)resolve(catalog);else reject(Error('Spatial catalog missing'));};script.onerror=()=>reject(Error('Spatial catalog unavailable'));document.head.append(script);}).catch(e=>{loading=null;throw e;});
      return loading;
    }
    function inventory(){
      const p=getPeriod();
      const maps=evidence.spatialEntries(catalog,new URL('./titan/',location.href).href);
      const external=(window.TitanAnalysis?.sources||[]).flatMap(c=>[c.image,c.alternate?.image].filter(Boolean).map((url,i)=>({id:url,title:c.title+(i?' · '+c.alternate.label:''),source:url,provider:c.source,product:c.id,domain:'global / regional',kind:'External diagnostic — '+c.type,section:'diagnosis',context:c.prompt,external:true})));
      const points=typeof pendingPreviewChartData!=='undefined'&&pendingPreviewChartData&&previewIsCurrent(pendingPreviewChartData.manifest)?evidence.pointEntries(pendingPreviewChartData,p):[];
      entries=[...points,...maps,...external];
      for(const [i,k] of ['product','model','domain','valid'].entries()){
        const f=filters[i],old=f.value;f.replaceChildren(new Option('All '+k+'s',''));
        const values=[...new Set(entries.map(c=>k==='valid'?c.valid_utc||c.valid_start_utc||'unknown':c[k]||'unknown'))].sort();
        for(const v of values)f.add(new Option(k==='valid'&&v!=='unknown'?evidence.wita(v):v,v));
        if(values.includes(old))f.value=old;
      }
    }
    function previewImage(c){return c.image||(c.series?evidence.pointImage(c):c.source);}
    function enlarge(c){const d=el('report-image-inspector');el('report-inspector-title').textContent=c.title;el('report-inspector-meta').textContent=evidence.metadata(c);const im=el('report-inspector-image');im.src=previewImage(c);im.alt=c.title;d.showModal();}
    el('report-inspector-close').onclick=()=>el('report-image-inspector').close();
    function showSelection(){
      const target=el('report-layout-preview'),layout=el('report-layout').value;target.replaceChildren();target.className='report-layout-preview single';
      let previous=null, group=null;
      for(const [i,c] of TitanShiftReport.orderCharts(charts).entries()){
        const card=text('article','');const im=document.createElement('img');im.src=c.image;im.alt=c.title;im.className='report-thumb';
        const warnings=previous&&groupOf(previous)===groupOf(c)&&layout!=='single'?evidence.comparison(previous,c,layout==='sequence'):[];
        card.append(im,text('strong','Gambar '+(i+1)+'. '+c.title),text('small',evidence.metadata(c)));
        if(c.caption)card.append(text('p',c.caption));
        if(warnings.length){const w=text('p','Comparison caution: '+warnings.join('; '));w.className='report-warning';card.append(w);}
        if(!evidence.overlaps(c,getPeriod())){const w=text('p','Outside period or unverified valid time');w.className='report-warning';card.append(w);}
        if(!previous||groupOf(previous)!==groupOf(c)){group=text('section','');group.className='report-layout-preview '+layout;const h=text('h5',({diagnosis:'Atmospheric diagnosis',observations:'Observations and nowcast',guidance:'Model guidance'})[groupOf(c)]);h.style.gridColumn='1 / -1';group.append(h);target.append(group);}group.append(card);previous=c;
      }
    }
    async function select(c,button){
      button.disabled=true;
      try{
        let image=c.series?evidence.pointImage(c):c.image;
        if(!image){const response=await fetch(c.source,{credentials:'omit',signal:AbortSignal.timeout(10000)});if(!response.ok)throw Error('Image fetch unavailable');const blob=await response.blob();if(!/^image\/(png|webp|jpeg)$/.test(blob.type))throw Error('Original format cannot be embedded; import a verified PNG or JPEG instead.');if(blob.size>maxImageLength*.72)throw Error('Image too large; import a smaller verified copy.');image=await dataUrl(blob);}
        const {series,lo,hi,...metadata}=c;
        pickerStatus.textContent=addChart({...metadata,image,captured:now()});showSelection();
      }catch(e){pickerStatus.textContent=(e.message||'Capture unavailable')+(c.external?' · Use original source and manual image import; no cross-origin workaround.':'');}
      finally{button.disabled=false;}
    }
    function draw(){
      grid.replaceChildren();const p=getPeriod();if(!p){pickerStatus.textContent='Choose a valid WITA review period.';return;}
      const [product,model,domain,valid]=filters.map(f=>f.value);
      const showUnknown=el('report-unknown-time').checked;
      const matching=entries.filter(c=>(evidence.overlaps(c,p)||(showUnknown&&!evidence.range(c)))&&(!product||product===(c.product||'unknown'))&&(!model||model===(c.model||'unknown'))&&(!domain||domain===(c.domain||'unknown'))&&(!valid||valid===(c.valid_utc||c.valid_start_utc||'unknown')));
      const size=18;page=Math.max(0,Math.min(page,Math.ceil(matching.length/size)-1));
      for(const c of matching.slice(page*size,(page+1)*size)){
        const card=text('article','');const im=document.createElement('img');im.src=previewImage(c);im.alt=c.title;im.loading='lazy';im.className='report-thumb';im.onerror=()=>{im.hidden=true;card.append(text('small','Image unavailable from source'));};
        const add=makeButton('Select',()=>select(c,add));card.append(im,text('strong',c.title),text('small',evidence.metadata(c)),makeButton('Enlarge',()=>enlarge(c)),add);
        if(c.external){const link=text('a','Original source');link.href=c.source;link.target='_blank';link.rel='noopener noreferrer';card.append(link);const time=document.createElement('input');time.type='datetime-local';time.setAttribute('aria-label','Verified printed valid time WITA for '+c.title);time.onchange=()=>{const epoch=Date.parse(time.value+'+08:00');if(Number.isFinite(epoch))c.valid_utc=new Date(epoch).toISOString();else delete c.valid_utc;};card.append(text('small','Enter printed valid time in WITA before selecting, if known.'),time);}
        grid.append(card);
      }
      el('report-picker-page').textContent=matching.length?'Page '+(page+1)+' / '+Math.ceil(matching.length/size)+' · '+matching.length+' results':'No matching evidence in published inventory';
      el('report-picker-prev').disabled=page===0;el('report-picker-next').disabled=(page+1)*size>=matching.length;
    }
    const refresh=()=>{inventory();page=0;draw();showSelection();};
    el('report-capture-spatial').onclick=async()=>{picker.hidden=!picker.hidden;if(picker.hidden)return;refresh();try{await reloadCatalog();refresh();pickerStatus.textContent='Published spatial inventory loaded. Native scales are not changed.';}catch(e){pickerStatus.textContent=e.message+'; point and external sources remain available.';}};
    el('report-picker-refresh').onclick=async()=>{try{await reloadCatalog();}catch(e){pickerStatus.textContent=e.message;}refresh();};
    for(const f of [...filters,el('report-unknown-time')])f.onchange=()=>{page=0;draw();};
    el('report-picker-prev').onclick=()=>{page--;draw();};el('report-picker-next').onclick=()=>{page++;draw();};
    el('report-period-preset').onchange=()=>{setPreset();savePeriod();invalidate();refresh();};
    for(const id of ['report-period-start','report-period-end'])el(id).onchange=()=>{el('report-period-preset').value='custom';savePeriod();invalidate();refresh();};
    el('report-layout').onchange=()=>{savePeriod();invalidate();showSelection();};
    el('report-manual-add').onclick=async()=>{
      try{
        const file=el('report-manual-image').files[0],title=el('report-manual-title').value.trim(),provider=el('report-manual-source').value.trim(),time=el('report-manual-time').value;
        if(!file||!title||!provider||!time||!/^image\/(png|webp|jpeg)$/.test(file.type)||file.size>maxImageLength*.72)throw Error('Use a PNG, JPEG or WebP within 5.7 MB, title, source and printed WITA valid time.');
        const valid=new Date(time+'+08:00').toISOString(),kind=el('report-manual-kind').value;
        const c={id:'manual:'+now()+':'+file.name,title,provider,source:provider,kind,section:kind==='Observation'?'observations':kind==='Model guidance'?'guidance':'diagnosis',valid_utc:valid,product:el('report-manual-product').value.trim()||null,domain:el('report-manual-domain').value.trim()||null,unit:el('report-manual-unit').value.trim()||null,scale:el('report-manual-scale').value.trim()||null,context:'Forecaster-imported image; printed time entered manually.',image:await dataUrl(file),captured:now()};
        pickerStatus.textContent=addChart(c);showSelection();
      }catch(e){pickerStatus.textContent=e.message;}
    };
    document.querySelector('.shift-notes').addEventListener('input',e=>{if(e.target.id?.startsWith('shift-'))invalidate();});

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
        const period = getPeriod();
        if(!period){status.textContent='Select a valid WITA review period before export.';return;}
        const report = !preview && frozenReport ? frozenReport : { id, created, ...snapshot(created,period), charts: charts.map(c=>({...c})), period, layout:el('report-layout').value };
        frozenReport=report;
        const html=TitanShiftReport.renderReport(report);
        if(preview){const frame=el('report-inline-preview');frame.srcdoc=html;frame.hidden=false;}
        last = TitanShiftReport.manifestFor(report);
        download(html, 'text/html;charset=utf-8', `${report.id}.html`, preview);
        el('shift-export-manifest').disabled = false;
        status.textContent = preview ? 'Report opened. Use Print / Save PDF to save it.' : 'Report downloaded with embedded charts.';
    }

    el('shift-preview-report').onclick = () => exportReport(true);
    el('shift-export').onclick = () => exportReport(false);
    el('shift-export-manifest').onclick = () => {
        if (last) download(JSON.stringify(last, null, 2), 'application/json', `${last.report_id}.json`);
    };
    renderCharts();
    return { clear() { charts = []; last = null; invalidate(); el('report-period-preset').value='shift';el('report-layout').value='single';setPreset();try{sessionStorage.removeItem(periodKey);}catch(_){}saveCharts(); renderCharts(); el('shift-export-manifest').disabled = true; status.textContent = ''; } };
}
