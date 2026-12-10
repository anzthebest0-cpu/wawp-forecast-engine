/* Forecaster review tools. No scoring, forecast calculation, or operational promotion. */
(function(root){
'use strict';
const steps=[
 {id:'handover',title:'1 · Issued forecast',desc:'Review the WAWP TAF and BMKG Tanggetada forecast.',target:'forecast-references'},
 {id:'observe',title:'2 · Station conditions',desc:'Latest METAR/SPECI, AWOS trend and source times.',tab:'tab-observations'},
 {id:'nowcast',title:'3 · Nowcast',desc:'Cell location, growth, movement and near-term hazards.',tab:'tab-nowcast'},
 {id:'atmosphere',title:'4 · Atmospheric analysis',desc:'Regional drivers, local triggers and spatial maps.',tab:'tab-regional'},
 {id:'point',title:'5 · Airport guidance',desc:'Compare model timing, spread and matching valid times.',tab:'tab-meteogram'},
 {id:'consistency',title:'6 · Forecast consistency',desc:'Record differences between the issued TAF, observations and guidance.',field:'shift-models'},
 {id:'review',title:'7 · Monitor & report',desc:'Record what to monitor and when to review it.',field:'shift-monitor'}
];
function tafSchedule(now){
 const hour=3600000,cycle=6*hour,window=15*60000;
 let start=Math.floor((now+hour)/cycle)*cycle-hour;
 if(now>start+window)start+=cycle;
 return {start,end:start+window,validFrom:start+hour,validTo:start+25*hour,open:now>=start};
}
const p=(id,label)=>({id,label});
const diagnostics=[
 {scale:'synoptic',domain:'regional',title:'Pressure and low-level circulation',prompt:'Locate pressure gradients, troughs and wind confluence. MSLP products are model-specific; inspect valid time.',products:[p('mslp','MSLP'),p('PMSL','ICON MSLP'),p('wind925','925 hPa wind'),p('wind850','850 hPa wind'),p('z500','500 hPa height')]},
 {scale:'synoptic',domain:'regional',title:'Moisture supply and transport',prompt:'Compare precipitable water, low-level humidity and moisture flux. MFC sign, native grids and terrain masking matter.',products:[p('pwv','PWV'),p('TQV','ICON TQV'),p('rh850','850 hPa RH'),p('rh700','700 hPa RH'),p('flux925','925 hPa moisture flux'),p('mfc925','925 hPa MFC'),p('mfc850','850 hPa MFC')]},
 {scale:'meso',domain:'sulawesi',title:'Instability and convective inhibition',prompt:'Compare model definitions; CAPE alone does not prove convection. These are model forecasts, not soundings.',products:[p('cape','CAPE'),p('CAPE_ML','ICON ML CAPE'),p('cin','CIN'),p('mucape','MU CAPE'),p('ki','K index'),p('li','Lifted index'),p('si','Showalter index')]},
 {scale:'meso',domain:'sulawesi',title:'Vertical structure and simulated echoes',prompt:'Assess 850–200 hPa shear and freezing height. Reflectivity is simulated, not observed radar. Shear is not aviation LLWS.',products:[p('shear','Deep-layer shear'),p('freeze','Freezing height'),p('refc','Simulated reflectivity')]},
 {scale:'local',domain:'kolaka',title:'Rain and wind impact guidance',prompt:'Compare identical rain accumulation windows and gust definitions; verify with observations. No warning is generated.',products:[p('rain','Accumulated rain'),p('gust_1h','Hourly maximum gust'),p('gust_instant','Instantaneous gust')]}
];
const api={steps,diagnostics,tafSchedule};if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.TitanWorkflow=api;
})(typeof globalThis!=='undefined'?globalThis:this);
let loadWorkflowReadiness=()=>{};
function setupForecastWorkflow(){
 const el=id=>document.getElementById(id),root=el('workflow-steps');if(!root)return;
 const reviewed = new Set();
 const labels = {
  period:'Review period', 'active-taf':'Issued TAF and warnings', evidence:'Observation evidence',
  models:'Forecast consistency', monitor:'Monitoring and handover', nowcast:'Nowcast',
  drivers:'Atmospheric drivers', synthesis:'Forecaster synthesis', uncertainty:'Uncertainty', qc:'QC and review reference'
 };
 const fields = Object.keys(labels);
 const storageKey = 'titan:wawp:shift-draft:v1', maxAge = 12 * 3600000;
 const fieldLimit = key => key === 'period' ? 100 : 3000;
 let started = null, retainedNotes = '';
 const text = (tag, value, cls) => { const element = document.createElement(tag); element.textContent = value; if(cls) element.className = cls; return element; };

 function loadDraft(){
  try {
   const draft = JSON.parse(sessionStorage.getItem(storageKey));
   if(!draft) return null;
   const age = Date.now() - draft.started;
   if(draft.station !== 'WAWP' || !Number.isFinite(age) || age < 0 || age >= maxAge || !Array.isArray(draft.reviewed) || !draft.fields){
    sessionStorage.removeItem(storageKey);
    return null;
   }
   return draft;
  } catch (_) { return null; }
 }

 function saveDraft(){
  started ??= Date.now();
  const status = el('shift-note-status');
  if(Date.now() - started >= maxAge){
   status.textContent = 'Draft cache expired. Export or clear before refreshing.';
   return;
  }
  try {
   sessionStorage.setItem(storageKey, JSON.stringify({station:'WAWP', started, version:3, reviewed:[...reviewed],
    fields:Object.fromEntries(fields.map(key => [key, el('shift-'+key).value])), retainedNotes}));
   status.textContent = '';
  } catch (_) { status.textContent = 'Draft cache unavailable. Export before refreshing.'; }
 }

 const saved = loadDraft();
 if(saved){
  started = saved.started;
  for(const key of fields) if(typeof saved.fields[key] === 'string') el('shift-'+key).value = saved.fields[key].slice(0, fieldLimit(key));
  for(const id of saved.reviewed) if(TitanWorkflow.steps.some(step => step.id === id)) reviewed.add(id);
  if(typeof saved.retainedNotes === 'string') retainedNotes = saved.retainedNotes.slice(0, 40000);
  if(saved.version === 2){
   const oldFields = ['base-wind','base-vis','base-weather','base-cloud','base-evidence'];
   const legacy = oldFields.filter(key => typeof saved.fields[key] === 'string' && saved.fields[key].trim())
    .map(key => key.slice(5) + ' · ' + saved.fields[key].slice(0, 3000));
   if(Array.isArray(saved.changes)) for(const [index, row] of saved.changes.slice(0, 12).entries()){
    if(!row || typeof row !== 'object') continue;
    const line = ['window','wind','vis','weather','cloud','evidence'].filter(key => typeof row[key] === 'string' && row[key].trim())
     .map(key => key + ' · ' + row[key].slice(0, 3000)).join(' | ');
    if(line) legacy.push('Change ' + (index+1) + ' · ' + line);
   }
   retainedNotes = legacy.join('\n').slice(0, 40000);
  }
 }
 for(const key of fields) el('shift-'+key).addEventListener('input', saveDraft);
 function openNotes(field){
  el('global-handover').click();
  el(field).focus();
  el(field).scrollIntoView({block:'nearest'});
 }
 el('open-consistency').onclick = () => openNotes('shift-models');
 const update = () => el('workflow-count').textContent = reviewed.size+' / '+TitanWorkflow.steps.length+' reviewed';
 for(const step of TitanWorkflow.steps){
  const card = text('article', '', 'workflow-step');
  card.append(text('h4', step.title), text('p', step.desc));
  const button = text('button', step.target ? 'Open references' : step.field ? 'Open notes' : 'Open workspace');
  button.type = 'button';
  button.dataset.workflowStep = step.id;
  button.onclick = () => {
   if(step.target) el(step.target).focus();
   else if(step.field) openNotes(step.field);
   else switchTab(step.tab);
  };
  const label = document.createElement('label');
  const checkbox = document.createElement('input');
  checkbox.type = 'checkbox';
  checkbox.dataset.review = step.id;
  checkbox.checked = reviewed.has(step.id);
  checkbox.onchange = () => {
   if(checkbox.checked) reviewed.add(step.id);
   else reviewed.delete(step.id);
   update();
   saveDraft();
  };
  label.append(checkbox, document.createTextNode('Reviewed'));
  card.append(button, label);
  root.append(card);
 }
 update();
 if(saved) el('shift-note-status').textContent = 'Shift draft restored.';
 const references = setupForecastReferences();
 const read = id => el(id)?.textContent?.trim() || '—';
 const report = setupShiftReport((now,period) => {
  const notes = Object.fromEntries(fields.map(key => [labels[key], el('shift-'+key).value]));
  if(retainedNotes) notes['Prior preparation notes'] = retainedNotes;
  return {
   sources: { ...references.snapshot(now,period), bmkgPage:TitanForecastReference.BMKG_PAGE, bmkgUrl:TitanForecastReference.BMKG_API },
   observations: { metar:read('obs-metar-text'), metarTime:read('obs-metar-time'), metarStatus:read('obs-metar-status'), awosTime:read('brief-awos-time'),
    wind:read('brief-wind'), temperature:read('brief-tt'), status:read('brief-source-status'),
    visibility:read('brief-vis'), weather:read('brief-weather'), sky:read('brief-sky'), qnh:read('brief-qnh') },
   awosHistory:typeof reportAwosSnapshot==='function'?reportAwosSnapshot(now,period):null,
   guidance:typeof terminalCurrent==='function'&&terminalCurrent() ? TitanReportEvidence.summarize(terminalState.rows, matchingPointMembers(terminalState.manifest,true),period,previewValidEpoch,terminalState.manifest):null,
   notes, reviewed:TitanWorkflow.steps.filter(step => reviewed.has(step.id)).map(step => step.title)
  };
 });
 el('shift-reset').onclick = () => {
  try { sessionStorage.removeItem(storageKey); } catch (_) { /* cache disabled */ }
  started = null;
  retainedNotes = '';
  reviewed.clear();
  root.querySelectorAll('input').forEach(input => { input.checked = false; });
  fields.forEach(key => { el('shift-'+key).value = ''; });
  report.clear();
  update();
  el('shift-note-status').textContent = 'Shift notes and report settings cleared.';
 };
 const stats=(target,items)=>{const grid=text('div','','evidence-status-grid');for(const [name,value] of items){const card=text('div','','evidence-stat');card.append(text('span',name),text('strong',value==null?'Unavailable':String(value)));grid.append(card);}target.append(grid);};
 const run=(target,name,r)=>{const row=text('div','','evidence-run');row.append(text('span',name));if(r&&Number.isSafeInteger(r.id)&&r.id>0){const stamp=Date.parse(r.updated_at||'');const a=text('a',(r.conclusion||r.status)+(Number.isFinite(stamp)?' · '+TitanPreview.label(stamp,'WITA'):''));a.href='https://github.com/anzthebest0-cpu/wawp-forecast-engine/actions/runs/'+r.id;a.target='_blank';a.rel='noopener noreferrer';row.append(a);}else row.append(text('span','Not observed'));target.append(row);};
 async function status(){
  const health=el('workflow-health'),research=el('prospective-readiness');
  try{const response=await fetch('data/workflow-readiness.json',{cache:'no-store'});if(!response.ok)throw Error('unavailable');const data=await response.json();if(data.schema!==1)throw Error('schema');
   health.replaceChildren();research.replaceChildren();
   health.append(text('p','Evidence captured: '+data.as_of_utc+' · publication-time snapshot','section-note'));
   run(health,'Point-model refresh',data.runs.point_refresh);run(health,'Latest spatial attempt',data.runs.rolling);
   if(data.runs.rolling_success?.id!==data.runs.rolling?.id)run(health,'Last successful spatial workflow',data.runs.rolling_success);
   if(data.runs.scheduled?.id!==data.runs.rolling?.id)run(health,'Latest scheduled spatial attempt',data.runs.scheduled);
   if(data.runs.r2_trial)run(health,'R2 archive / restore trial',data.runs.r2_trial);
   else{run(health,'Legacy numerical archive',data.runs.archive);run(health,'Legacy numerical restore proof',data.runs.restore);}
   const checkpoint=data.refresh_health;
   if(checkpoint&&Number.isSafeInteger(checkpoint.run)){
    const phase=p=>({passed:'Passed',failed:'Requires review',not_required:'No new checkpoint',unknown:'Unknown'})[p?.status]||'Unknown';
    const active=checkpoint.retention?.status==='not_required'?checkpoint.preflight?.active_managed:checkpoint.retention?.active_managed;
    stats(health,[['Retention preflight',phase(checkpoint.preflight)],['Post-collection retention',phase(checkpoint.retention)],['Verified active checkpoints',active]]);
    health.append(text('p','Checkpoint evidence: run '+checkpoint.run+' · '+checkpoint.as_of_utc+' · preflight counts reflect inventory before collection; unknown does not mean healthy.','section-note'));
   }else health.append(text('p','Checkpoint health not yet recorded; a successful refresh is not proof of successful retention.','section-note'));
   const history=document.createElement('details');history.append(text('summary','Publication and research run history'));run(history,'Previous public deployment',data.runs.publication);run(history,'Prospective shadow research',data.runs.shadow);health.append(history);
   health.append(text('p','A successful workflow is not necessarily an advancing forecast or complete numerical archive. Inspect linked reports. Permanent Drive recovery and restore require separate proof.','section-note'));
   const s=data.shadow;if(!s){research.append(text('p','Counts-only artifact unavailable. Current skill cannot be established.','section-note'));return;}
   research.append(text('p','Research initialization: '+s.initialization_utc+' · source run '+s.run,'section-note'));
   const observed=Date.parse(s.latest_training_observation_utc||'');const age=(Date.now()-observed)/3600000;
   research.append(text('p',Number.isFinite(age)&&age>=0?'Latest training observation in this immutable research run: '+TitanPreview.label(observed,'UTC')+' / '+TitanPreview.label(observed,'WITA')+' · '+age.toFixed(1)+' h before browser time. This is not live AWOS status.':'Latest training observation time unavailable for this research run.','section-note'));
   if(!s.awos_freshness_gate_passed)research.append(text('p','Training freshness gate did not pass at issuance. Update the authorized monthly hourly AWOS source; rerun research without changing already issued forecasts. Missing observations must remain pending.','section-note'));
   const support=(v,n)=>Number.isSafeInteger(v)?v+' / '+n:'Unavailable';
   stats(research,[['All-fits active evaluation days',support(s.integrated?.distinct_all_fits_active_days,30)],['All-fits active wet valid times',support(s.integrated?.distinct_all_fits_active_wet_times,20)],['AWOS freshness gate',s.awos_freshness_gate_passed?'Passed':'Not passed']]);
   const detail=document.createElement('details');detail.append(text('summary','Research sample and candidate counts'));
   const m=s.matching;
   if(m){
    stats(research,[['Matched elapsed rows',support(m.matched,m.elapsed)],['Elapsed rows awaiting AWOS',m.awaiting_awos]]);
    stats(detail,[['Future forecast rows',m.future_valid],['Before archive start',m.before_awos_archive],['Missing archive hour or rain window',m.missing_awos_hour],['Invalid or unavailable observation',m.invalid_or_unavailable_observation],['No elapsed AWOS archive',m.no_awos_archive]]);
    detail.append(text('p','Counts are forecast rows, not unique observation hours. A six-hour rainfall window must contain all six interval-ending hourly observations. Awaiting AWOS is not a forecast error.','section-note'));
   }else detail.append(text('p','This research artifact predates the matching-reason breakdown. Rerun research to distinguish archive latency from internal missing data.','section-note'));
   stats(detail,[['Source models',s.source_models],['Raw rows (current cycle)',s.raw_rows],['Candidate rows (current cycle)',s.candidate_rows],['Pending / unobserved rows',s.pending_or_unobserved_rows],['Scored groups',s.scored_groups],['Verified integrated vectors',s.integrated?.verified_vectors]]);research.append(detail);
   research.append(text('p','Review minima: 30 distinct verified days and 20 wet valid times with all three fits active. '+(s.integrated?.review_minimum_sample_met?'Sample minimum reported met; independent skill review still required.':'Sample minimum not established. No promotion.'),'section-note'));
  }catch(_){for(const e of [health,research])if(e)e.textContent='Workflow status unavailable. Check GitHub Actions directly; no readiness inferred.';}
 }
 let readinessRequested=false;
 loadWorkflowReadiness=()=>{if(readinessRequested)return;readinessRequested=true;return status();};
 if(['tab-health','tab-verify'].some(id=>el(id)?.classList.contains('active')))loadWorkflowReadiness();
}


