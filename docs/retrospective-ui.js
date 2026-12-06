/* Read-only archived-cycle diagnostics. Never used by the forecast pipeline. */
const retrospectiveNames={
 temperature_2m:'Temperature',dew_point_2m:'Dewpoint',pressure_msl:'MSL pressure',
 wind_speed_10m:'Wind speed',wind_direction_10m:'Wind direction',precipitation:'Hourly precipitation'
};
const retrospectiveRequests=new Map();
function fetchRetrospective(parameter){
 if(!Object.hasOwn(retrospectiveNames,parameter))return Promise.resolve(null);
 if(!retrospectiveRequests.has(parameter)){
  const task=fetch('data/retrospective-'+parameter+'.json.gz',{signal:AbortSignal.timeout(20000)})
   .then(async response=>{
    if(!response.ok)throw Error('Missing diagnostic export');
    const bytes=new Uint8Array(await response.arrayBuffer());
    if(bytes[0]===31&&bytes[1]===139){
     const stream=new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));
     return await new Response(stream).json();
    }
    return JSON.parse(new TextDecoder().decode(bytes));
   }).catch(()=>null);
  retrospectiveRequests.set(parameter,task);
 }
 return retrospectiveRequests.get(parameter);
}
function researchTable(root,headers,rows){
 root.replaceChildren();
 const table=document.createElement('table');table.className='historical-score-table';
 const cell=(row,tag,value)=>{const e=document.createElement(tag);e.textContent=value;row.append(e);};
 const head=table.createTHead().insertRow();headers.forEach(v=>cell(head,'th',v));
 const body=table.createTBody();for(const values of rows){const row=body.insertRow();values.forEach((v,i)=>cell(row,i===0?'th':'td',v));}
 root.append(table);
}
function setupRetrospectiveVerification(meta){
 const el=id=>document.getElementById(id),status=el('retro-status');
 if(!meta||meta.schema!=='wawp-retrospective-verification-v1'){
  status.textContent='Validated retrospective export unavailable. Historical scores remain in the archived reference below.';return;
 }
 const selectors=['retro-param','retro-cohort','retro-season','retro-lead','retro-model'].map(el);
 const [param,cohort,season,lead,model]=selectors;
 const count=n=>Number.isSafeInteger(n)?n.toLocaleString():'—';
 const metric=v=>typeof v==='number'&&Number.isFinite(v)?v.toFixed(3):'—';
 const ci=v=>Array.isArray(v)&&v.length===2?v.map(metric).join(' to '):'—';
 const stamp=s=>s?TitanPreview.label(Date.parse(s),'WITA'):'Unavailable';
 status.textContent='Paired valid-time coverage: '+stamp(meta.paired_start_utc)+' – '+stamp(meta.paired_end_utc)+'. '+count(meta.accepted_cycles)+' accepted model cycles; '+count(meta.conflicting_cycles)+' conflicts excluded. AWOS archive: '+count(meta.observation_hours)+' hourly timestamps through '+stamp(meta.observation_end_utc)+'. Exported '+stamp(meta.generated_at_utc)+'.';
 const provenance=meta.observation_provenance;
 if(provenance?.recovered_checkpoint_hourly_records>0)status.textContent+=' AWOS provenance: '+count(provenance.original_hourly_records)+' original-file hours and '+count(provenance.recovered_checkpoint_hourly_records)+' hours recovered from the verified checkpoint.';
 let chart=null,generation=0;
 function models(){
  const previous=model.value;model.replaceChildren(...(meta.cohorts[cohort.value]||[]).map(m=>new Option(m,m)));
  if(Array.from(model.options).some(o=>o.value===previous))model.value=previous;
  else if(Array.from(model.options).some(o=>o.value==='ECMWF_HRES'))model.value='ECMWF_HRES';
 }
 function clear(){
  if(chart){chart.destroy();chart=null;}
  for(const id of ['retro-hour-chart','retro-hour-table','retro-lead-table','retro-comparison','retro-coverage'])el(id).replaceChildren();
 }
 async function render(){
  const token=++generation;clear();el('retro-result').textContent='Loading paired archive diagnostics…';
  const parameter=param.value;
  const payload=await fetchRetrospective(parameter);
  if(token!==generation)return;
  if(!payload||payload.schema!==meta.schema||payload.generated_at_utc!==meta.generated_at_utc||payload.parameter!==parameter){
   el('retro-result').textContent='Paired diagnostic export unavailable or from a different archive generation.';return;
  }
  const bands=payload.groups?.[cohort.value]?.[season.value];
  const group=bands?.[lead.value];
  if(!group){el('retro-result').textContent='No matching archive cohort.';return;}
  const unit=meta.units[parameter],selected=model.value,overall=group.overall;
  el('retro-result').textContent=count(overall.n)+' common initialization/valid-time pairs · '+count(overall.days)+' distinct WITA days · '+count(overall.valid_hours)+' distinct valid hours. '+(parameter==='wind_direction_10m'?'Direction bias is circular; positive means clockwise.':'Bias = forecast − observation.')+' Each score requires '+meta.min_pairs+' pairs and '+meta.min_days+' distinct days.';
  const overallScore=overall.scores[selected];
  const rain=parameter==='precipitation';
  el('retro-rain-note').hidden=!rain;
  if(rain)el('retro-rain-note').textContent='Hourly total precipitation, interval ending at labelled time. '+(overallScore?count(overallScore.wet_days)+' distinct days meeting ≥'+meta.rain_threshold_mm_h+' mm/h; ':'')+'Event scores require '+meta.min_wet_days+' wet days per group. Episode onset and gust verification require additional suitable evidence.';
  const label=parameter==='wind_direction_10m'?'Circular bias':'Mean bias';
  researchTable(el('retro-comparison'),['Model',label+' ('+unit+')','MAE ('+unit+')','RMSE ('+unit+')','MAE Δ vs GFS','95% weekly-block interval',...(rain?['POD','FAR','CSI']:[])],
   meta.cohorts[cohort.value].map(m=>{const s=overall.scores[m]||{};return [m,metric(s.bias),metric(s.mae),metric(s.rmse),metric(s.mae_delta_vs_gfs),ci(s.mae_delta_ci95),...(rain?[metric(s.pod),metric(s.far),metric(s.csi)]:[])];}));
  researchTable(el('retro-lead-table'),['Lead from init','Paired N','Days','Bias ('+unit+')','MAE ('+unit+')','RMSE ('+unit+')'],
   Object.entries(bands).map(([name,g])=>{const s=g.overall.scores[selected]||{};return [name,count(g.overall.n),count(g.overall.days),metric(s.bias),metric(s.mae),metric(s.rmse)];}));
  const hours=group.hours.map((g,h)=>{const s=g.scores[selected]||{};return {hour:String(h).padStart(2,'0')+':00',n:g.n,days:g.days,bias:s.bias??null,mae:s.mae??null,interval:s.bias_ci95};});
  researchTable(el('retro-hour-table'),['Hour WITA','Paired N','Days',label+' ('+unit+')','MAE ('+unit+')','Bias 95% interval'],
   hours.map(x=>[x.hour,count(x.n),count(x.days),metric(x.bias),metric(x.mae),ci(x.interval)]));
  const coverage=meta.coverage[parameter];
  researchTable(el('retro-coverage'),['Model','Available pairs','Potential observed pairs','Coverage'],
   Object.entries(coverage.by_model).map(([m,n])=>[m,count(n),count(coverage.observed_candidates),coverage.observed_candidates?(100*n/coverage.observed_candidates).toFixed(1)+'%':'—']));
  el('retro-chart-title').textContent=selected+' · '+retrospectiveNames[parameter]+' · '+lead.value;
  if(!hours.some(h=>h.bias!==null)){el('retro-hour-chart').textContent='No hourly bins meet minimum sample coverage. See paired counts below.';return;}
  if(typeof ApexCharts==='undefined'){el('retro-hour-chart').textContent='Plot unavailable. Values are available in the hourly table.';return;}
  chart=new ApexCharts(el('retro-hour-chart'),{
   chart:{type:'line',height:285,background:'transparent',toolbar:{show:false},animations:{enabled:false}},
   series:[{name:label,data:hours.map(h=>h.bias)}],colors:['#247ba0'],stroke:{curve:'straight',width:2},markers:{size:3},
   xaxis:{categories:hours.map(x=>x.hour),tickAmount:6,title:{text:'Valid hour (WITA)'}},
   yaxis:{title:{text:label+' ('+unit+')'}},annotations:{yaxis:[{y:0,borderColor:'#64748b',strokeDashArray:3}]},
   tooltip:{custom:({dataPointIndex})=>{const h=hours[dataPointIndex];return '<div class="retro-tooltip">'+h.hour+' WITA<br>'+metric(h.bias)+' '+unit+'<br>N='+h.n+' · '+h.days+' days</div>';}},dataLabels:{enabled:false}
  });
  try{await chart.render();}catch(_){if(token===generation)el('retro-hour-chart').textContent='Plot unavailable. See hourly values below.';}
 }
 models();
 for(const s of selectors)s.onchange=()=>{if(s===cohort)models();render();};
 render();
}

function setupSeasonalClimatology(clim){
 const select=document.getElementById('clim-season-select'),summary=document.getElementById('clim-season-summary'),root=document.getElementById('clim-season-rain');
 if(!select||!summary||!root)return;
 const month=Number(new Intl.DateTimeFormat('en',{month:'numeric',timeZone:'Asia/Makassar'}).format(new Date()));
 if(!select.dataset.initialized){select.value=month>=11||month<=4?'wet':'dry';select.dataset.initialized='true';}
 let chart=null;
 function render(){
  const seasonal=clim.seasonal_profiles?.[select.value],rain=seasonal?.hourly?.rain||clim.rain_diurnal_cycle;
  const freq=rain?.frequency_pct||[],peak=TitanResearch.peak(freq),n=seasonal?.n??clim.metadata.total_observations;
  const fmt=v=>typeof v==='number'&&Number.isFinite(v)?v.toFixed(1):'—';
  const period=clim.metadata.data_period;
  const gust=seasonal?.hourly?.gust||clim.gust_diurnal_cycle,gustPeak=TitanResearch.peak(gust?.frequency_pct||[]);
  summary.textContent=(n??'—').toLocaleString()+' archived hourly records · '+(period?.start||'').slice(0,10)+' to '+(period?.end||'').slice(0,10)+' · Highest rain frequency: '+(peak===null?'—':String(peak).padStart(2,'0')+':00 WITA ('+fmt(freq[peak])+'%)')+' · Peak gust-event frequency: '+(gustPeak===null?'—':String(gustPeak).padStart(2,'0')+':00 WITA ('+fmt(gust.frequency_pct[gustPeak])+'%)')+'.';
  if(chart)chart.destroy();root.replaceChildren();
  if(!freq.length||typeof ApexCharts==='undefined'){root.textContent='Seasonal plot unavailable.';return;}
  chart=new ApexCharts(root,{chart:{type:'bar',height:250,toolbar:{show:false},background:'transparent',animations:{enabled:false}},series:[{name:'Rain frequency (%)',data:freq.map(v=>typeof v==='number'?Number(v.toFixed(2)):null)}],colors:['#247ba0'],xaxis:{categories:Array.from({length:24},(_,i)=>String(i).padStart(2,'0')),tickAmount:6,title:{text:'WITA'}},yaxis:{min:0,title:{text:'Rain frequency (%)'}},dataLabels:{enabled:false}});
  const current=chart;
  chart.render().catch(err=>{if(chart===current){root.textContent='Seasonal plot unavailable.';console.error(err);}});
 }
 select.onchange=render;render();
 return ()=>{select.onchange=null;if(chart){const current=chart;chart=null;current.destroy();}root.replaceChildren();};
}

function renderCurrentModelHealth(manifest,status){
 const root=document.getElementById('current-model-health');if(!root)return;
 const models=Object.entries(manifest?.models||{});
 if(status!=='Current'||!models.length){root.textContent='No current eligible point-model collections. '+(status||'Unavailable')+'.';return;}
 const stamp=s=>{const t=String(s||'').replace(' ','T');const ms=Date.parse(/(?:Z|[+-]\d{2}:\d{2})$/.test(t)?t:t+'Z');return Number.isFinite(ms)?TitanPreview.label(ms,'WITA'):'—';};
 researchTable(root,['Model','Collected (WITA)','Expires (WITA)','Rows'],models.map(([m,v])=>[m,stamp(v.scraped_at_utc),stamp(v.expires_at_utc),v.row_count??'—']));
}

document.addEventListener('DOMContentLoaded',()=>{
 const root=document.getElementById('health-awos-current');
 if(!root)return;
 const nodes=['obs-status','obs-time','obs-retrieved'].map(id=>document.getElementById(id)).filter(Boolean);
 const sync=()=>{root.textContent=nodes.map(e=>e.textContent.trim()).filter(Boolean).join(' · ')||'Station status unavailable.';};
 const observer=new MutationObserver(sync);for(const node of nodes)observer.observe(node,{childList:true,characterData:true,subtree:true});
 sync();
});
