/* Rolling AWOS history: read-only, no browser persistence. */
(function(root){
'use strict';
const HOUR=3600000,WINDOWS=[3,6,12,24];
const finite=v=>typeof v==='number'&&Number.isFinite(v);
function parseHistory(data,hours,now,obs){
 if(!data||data.schema!=='titan-awos-history-v1'||data.station!=='WAWP'||data.source!=='AWOSnet'||data.retention_hours!==24||data.window_hours!==hours||data.wind_reference!=='unverified_source_bearing'||!WINDOWS.includes(hours)||!Array.isArray(data.rows)||data.rows.length>1500||!Array.isArray(data.reports)||data.reports.length>1500)throw Error('history schema');
 const generated=obs.utc(data.generated_at_utc);
 if(!finite(generated)||generated>now||now-generated>120000)throw Error('history retrieval time');
 const start=generated-hours*HOUR,rows=[],seen=new Set(),reports=[];
 for(const raw of data.rows){
  const s=obs.snapshot(raw,now);
  const retrieved=obs.utc(raw.retrieved_at_utc);
  if(s.at<start||s.at>generated||!finite(retrieved)||retrieved<s.at||retrieved>generated||seen.has(s.at))throw Error('history timestamp');
  seen.add(s.at);rows.push(s);
 }
 for(const raw of data.reports){
  const r=obs.report(raw.report_text,raw.report_date_utc,now);
  if(r.at!==obs.utc(raw.observed_at_utc)||r.at<start||r.at>generated)throw Error('report timestamp');
  reports.push(r);
 }
 return {rows:rows.sort((a,b)=>a.at-b.at),reports:reports.sort((a,b)=>b.at-a.at),generated,start,hours};
}
function direction(s){
 const v=s?.values;
 return finite(v?.wind_speed_kt)&&v.wind_speed_kt>0&&finite(v.wind_direction_deg)?v.wind_direction_deg%360:null;
}
function circularChange(from,to){return finite(from)&&finite(to)?((to-from+540)%360)-180:null;}
function tendency(rows,minutes,key,now){
 const latest=rows[rows.length-1];
 if(!latest||!finite(latest.at)||latest.at>now||now-latest.at>300000)return null;
 const target=latest.at-minutes*60000;
 const old=rows.filter(s=>s.at<latest.at&&Math.abs(s.at-target)<=120000).sort((a,b)=>Math.abs(a.at-target)-Math.abs(b.at-target)||a.at-b.at)[0];
 if(!old)return null;
 const val=s=>key==='direction'?direction(s):key==='spread'?spread(s):s.values[key];
 const a=val(old),b=val(latest);
 if(!finite(a)||!finite(b))return null;
 return {difference:key==='direction'?circularChange(a,b):b-a,elapsedMinutes:(latest.at-old.at)/60000,from:a,to:b,fromAt:old.at,toAt:latest.at};
}
function spread(s){const {temperature_c:t,dewpoint_c:td}=s?.values||{};return finite(t)&&finite(td)&&t>=td?t-td:null;}
// Same endpoint contract in all workspaces: no interpolation or threshold-based weather classification.
const TENDENCIES=Object.freeze([
 ['Temperature','temperature_c',30,'°C','temp'],
 ['Altimeter','altimeter_setting_hpa',60,'hPa','pressure'],
 ['Wind speed','wind_speed_kt',15,'kt','wind'],
 ['Source bearing shift','direction',15,'°','wind'],
 ['Relative humidity','relative_humidity_pct',30,'pp','dew'],
 ['T − Td','spread',30,'°C','dew']
].map(Object.freeze));
function evolution(rows,now){
 const latest=rows.at(-1),recent=!!latest&&finite(latest.at)&&latest.at<=now&&now-latest.at<=300000;
 return {latestAt:latest?.at??null,state:!latest?'empty':recent?'recent':'stale',metrics:TENDENCIES.map(([label,key,minutes,unit,cls])=>({label,key,minutes,unit,cls,result:recent?tendency(rows,minutes,key,now):null}))};
}
function sparkSeries(rows,metric){
 const r=metric.result;if(!r||metric.key==='direction')return [];
 const get=s=>metric.key==='spread'?spread(s):s.values[metric.key];
 let segments=[],current=[],last=null;
 for(const s of rows){
  if(s.at<r.fromAt||s.at>r.toAt)continue;
  const v=get(s);
  if(!finite(v)||last!==null&&s.at-last>180000){if(current.length)segments.push(current);current=[];}
  if(!finite(v)){last=null;continue;}
  current.push({at:s.at,value:v});last=s.at;
 }
 if(current.length)segments.push(current);
 return segments;
}
const api={parseHistory,direction,circularChange,tendency,evolution,sparkSeries};
if(typeof module!=='undefined'&&module.exports){module.exports=api;return;}
root.TitanAwosHistory=api;
const el=id=>document.getElementById(id);
const tracks=[
 ['Temperature / dewpoint (°C)',[['temperature_c','Temperature','temp'],['dewpoint_c','Dewpoint','dew']]],
 ['Wind speed / gust (kt)',[['wind_speed_kt','2-min wind','wind'],['gust_kt','Gust','gust']]],
 ['Wind direction (°) · source bearing',[['direction','Non-calm bearings','wind']],true],
 ['Altimeter setting (hPa)',[['altimeter_setting_hpa','Altimeter','pressure']]],
 ['Relative humidity (%)',[['relative_humidity_pct','RH','dew']]],
 ['Current-hour rainfall (mm) · not summed',[['rain_current_hour_mm','Source accumulation','rain']]]
];
const value=(s,k)=>k==='direction'?direction(s):s.values[k];
const stamp=t=>new Date(t).toISOString().slice(0,16).replace('T',' ')+' UTC';
function plot(rows,start,end,track,models=[],options={}){
 const [title,series,bearing]=track,unified=Number.isFinite(options.now);
 const card=document.createElement('section');card.className='awos-history-track';
 if(unified)card.classList.add('unified-track');
 const h=document.createElement('h4');h.textContent=title;card.append(h);
 const obsValue=(s,k)=>value(s,k),modelValue=(s,k)=>s.values[k];
 const nums=rows.flatMap(s=>series.map(([k])=>obsValue(s,k))).concat(models.flatMap(s=>series.map(([k])=>modelValue(s,k)))).filter(finite);
 if(!nums.length){const p=document.createElement('p');p.className='section-note';p.textContent='No valid measurements in this window.';card.append(p);return card;}
 let lo=bearing?0:nums.length?Math.floor(Math.min(...nums)):0,hi=bearing?360:nums.length?Math.ceil(Math.max(...nums)):1;
 if(['wind_speed_kt','rain_current_hour_mm','model_rain','spread'].includes(series[0][0]))lo=Math.min(0,lo);
 if(series[0][0]==='relative_humidity_pct'||series[0][0]==='cloud_low'){lo=0;hi=100;}
 if(hi<=lo)hi=lo+1;
 const small=window.innerWidth<=660,W=small?420:unified?960:640,L=small?43:52,R=W-15,top=13,bottom=99,H=unified?142:152;
 const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox','0 0 '+W+' '+H);svg.setAttribute('role','img');svg.setAttribute('aria-label',title+' over the selected time window, with missing observations left as gaps');
 const add=(tag,attrs,txt)=>{const e=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,String(v));if(txt!==undefined)e.textContent=txt;svg.append(e);return e;};
 const X=t=>L+(t-start)/(end-start)*(R-L),Y=v=>bottom-(v-lo)/(hi-lo)*(bottom-top);
 if(unified){
  add('rect',{x:L,y:top,width:Math.max(0,X(options.now)-L),height:bottom-top,class:'unified-past'});
  add('rect',{x:X(options.now),y:top,width:Math.max(0,R-X(options.now)),height:bottom-top,class:'unified-future'});
 }
 for(let i=0;i<=4;i++){const v=lo+(hi-lo)*i/4,y=Y(v);add('line',{x1:L,x2:R,y1:y,y2:y,class:'obs-context-grid'});add('text',{x:L-5,y:y+4,'text-anchor':'end',class:'obs-context-label'},bearing?String(v):v.toFixed(1));}
 const zone=typeof titanPreviewSettings==='function'?titanPreviewSettings().zone:'UTC';
 svg.setAttribute('aria-label',title+' · '+zone+' time axis; missing observations left as gaps');
 const ticks=typeof TitanPreview!=='undefined'?TitanPreview.axisTicks(start,end,unified?(small?4:7):4,zone):[start,end];
 let previousDay='';
 for(const t of ticks){
  const stamp=typeof TitanPreview!=='undefined'?TitanPreview.label(t,zone,true):new Date(t).toISOString().slice(5,16).replace('T',' '),day=stamp.slice(0,5),hour=stamp.slice(6);
  const x=X(t),anchor=x<L+25?'start':x>R-25?'end':'middle';
  add('line',{x1:x,x2:x,y1:bottom,y2:bottom+4,class:'obs-context-grid'});
  add('text',{x,y:bottom+16,'text-anchor':anchor,class:'obs-context-label'},hour);
  if(day!==previousDay)add('text',{x,y:bottom+29,'text-anchor':anchor,class:'obs-context-label axis-date'},day);
  previousDay=day;
 }
 for(const [key,label,cls] of series){
  let d='',dots='',prev=null;
  for(const s of rows){const v=obsValue(s,key);if(!finite(v)){prev=null;continue;}const x=X(s.at),y=Y(v);
   dots+='M'+(x-.8).toFixed(2)+' '+y.toFixed(2)+'h1.6 ';
   if(!bearing){d+=(prev!==null&&s.at-prev<=180000?'L':'M')+x.toFixed(2)+' '+y.toFixed(2)+' ';prev=s.at;}
  }
  if(d)add('path',{d,class:'awos-history-line '+cls});
  if(dots)add('path',{d:dots,class:'awos-history-line '+cls+' points'});
  let fd='',md='',last=null;
  for(const s of models){const v=modelValue(s,key);if(!finite(v)){last=null;continue;}const x=X(s.at),y=Y(v);
   if(!bearing)fd+=(last!==null&&s.at-last===HOUR?'L':'M')+x.toFixed(2)+' '+y.toFixed(2)+' ';
   // Individual model valid-time markers remain visible even for a singleton.
   md+='M'+(x-2).toFixed(2)+' '+y.toFixed(2)+'h4 ';last=s.at;
  }
  if(fd)add('path',{d:fd,class:'awos-history-line '+cls+' model'});
  if(md)add('path',{d:md,class:'awos-history-line '+cls+' model-points'+(bearing?' model-bearing':'')});
 }
 if(unified){
  add('line',{x1:X(options.now),x2:X(options.now),y1:top,y2:bottom,class:'unified-now'});
  add('text',{x:X(options.now),y:10,'text-anchor':'middle',class:'unified-now-label'},'NOW');
  const cursor=add('line',{x1:L,x2:L,y1:top,y2:bottom,class:'unified-cursor',visibility:'hidden'});
  svg.dataset.start=String(start);svg.dataset.end=String(end);svg.dataset.left=String(L);svg.dataset.right=String(R);
  const choose=e=>{const matrix=svg.getScreenCTM();if(!matrix)return;const p=svg.createSVGPoint();p.x=e.clientX;p.y=e.clientY;const q=p.matrixTransform(matrix.inverse());if(q.x<L||q.x>R||q.y<top||q.y>bottom)return;selectUnifiedTime(start+(q.x-L)/(R-L)*(end-start));};
  svg.addEventListener('pointermove',e=>{if(e.pointerType==='mouse')choose(e);});svg.addEventListener('click',choose);
 }
 card.append(svg);
 const legend=document.createElement('div');legend.className='awos-history-legend';
 for(const [,label,cls] of series){const item=document.createElement('span'),swatch=document.createElement('i');swatch.className=cls;item.append(swatch,document.createTextNode(label));legend.append(item);}
 if(unified&&options.note)legend.append(document.createTextNode(options.note));
 else if(models.length)legend.append(document.createTextNode(' · dashed: model, solid: observations'));
 legend.append(document.createTextNode(' · Axis: '+zone));
 card.append(legend);return card;
}
let data=null,controller=null,timer=null,sequence=0,lastRequest=0;
function visible(){return document.visibilityState==='visible'&&['tab-intel','tab-observations','tab-meteogram','tab-nowcast'].some(id=>el(id)?.classList.contains('active'));}
function clear(message){
 data=null;unifiedSignature='';if(el('brief-history-status'))el('brief-history-status').textContent=message;el('brief-history-tracks')?.replaceChildren();el('nowcast-evolution-metrics')?.replaceChildren();if(el('nowcast-evolution-status'))el('nowcast-evolution-status').textContent=message;el('awos-history-status').textContent=message;el('awos-history-tracks').replaceChildren();el('awos-history-tendency').replaceChildren();el('awos-history-reports').replaceChildren();
 renderMeteogram(true);
}
let unifiedState=null,selectedTime=null,unifiedSignature='';
const modelFields={temperature_c:'Temperature',dewpoint_c:'Dewpoint',wind_speed_kt:'Wind',gust_kt:'Gust',model_pressure:'Pressure',model_rain:'Rain'};
function modelSample(r){
 const values={};for(const [k,v] of Object.entries(modelFields))values[k]=finite(r[v])?r[v]:null;
 values.direction=finite(r['Wind Dir.'])&&r['Wind Dir.']>=0&&r['Wind Dir.']<=360&&finite(r.Wind)&&r.Wind>0?r['Wind Dir.']%360:null;
 values.spread=finite(values.temperature_c)&&finite(values.dewpoint_c)?values.temperature_c-values.dewpoint_c:null;
 values.cloud_low=finite(r['Low Clouds'])?r['Low Clouds']:null;
 values.cloud_mid=finite(r['Mid Clouds'])?r['Mid Clouds']:null;
 values.cloud_high=finite(r['High Clouds'])?r['High Clouds']:null;
 return {at:previewValidEpoch(r.Datetime),values};
}
function selectUnifiedTime(t,fromTerminal=false){
 if(!unifiedState)return;
 const {rows,models,now,start,end}=unifiedState;
 const isObs=t<=now,points=isObs?rows:models;
 const match=points.reduce((best,s)=>!best||Math.abs(s.at-t)<Math.abs(best.at-t)?s:best,null);
 const tolerance=isObs?180000:1800000;
 selectedTime=match&&Math.abs(match.at-t)<=tolerance?match.at:t;
 const scrub=el('unified-time-slider');if(scrub){scrub.value=String(Math.max(0,Math.min(Number(scrub.max),Math.round((selectedTime-start)/60000))));scrub.setAttribute('aria-valuetext',titanPreviewLabel(selectedTime));}
 const out=el('unified-readout');if(!out)return;out.replaceChildren();
 const add=(v)=>{const span=document.createElement('span');span.textContent=v;out.append(span);};
 if(!match||Math.abs(match.at-t)>tolerance)add('No '+(isObs?'observation':'model hour')+' near '+titanPreviewLabel(t));
 else{
  add((isObs?'AWOS · ':'Model · ')+titanPreviewLabel(match.at));
  const fields=[['T','temperature_c','°C'],['Td','dewpoint_c','°C'],['Wind','wind_speed_kt','kt'],['Gust','gust_kt','kt'],['Bearing','direction','°']];
  for(const [label,k,unit] of fields){const v=k==='direction'?(isObs?direction(match):match.values.direction):match.values[k];add(label+' '+(finite(v)?v.toFixed(k==='direction'?0:1)+' '+unit:'—'));}
  if(!fromTerminal&&!isObs&&typeof terminalState!=='undefined'){const idx=terminalState.rows.findIndex(r=>previewValidEpoch(r.Datetime)===match.at);if(idx>=0&&terminalState.index!==idx)selectTerminalHour(idx);}
 }
 for(const svg of document.querySelectorAll('#awos-history-meteogram svg[data-start]')){
  const c=svg.querySelector('.unified-cursor'),a=Number(svg.dataset.start),b=Number(svg.dataset.end),l=Number(svg.dataset.left),r=Number(svg.dataset.right),x=l+(selectedTime-a)/(b-a)*(r-l);
  if(c){c.setAttribute('x1',x);c.setAttribute('x2',x);c.setAttribute('visibility',x>=l&&x<=r?'visible':'hidden');}
 }
}
function renderMeteogram(force=false){
 const mount=el('awos-history-meteogram');if(!mount||!el('tab-meteogram')?.classList.contains('active'))return;
 const now=Date.now(),past=Number(el('unified-history-hours')?.value||el('awos-history-hours').value),forecast=titanPreviewSettings().hours;
 const eligible=typeof obsContext!=='undefined'&&previewIsCurrent(obsContext.manifest,now);
 const history=data&&now-data.generated<=600000&&data.hours===past?data:null;
 // Stable axis until next minute, with forecast horizon synchronized to the existing selector.
 const clock=Math.floor(now/60000)*60000,start=clock-past*HOUR,end=Math.floor(clock/HOUR)*HOUR+forecast*HOUR;
 const signature=[clock,history?.generated,eligible?obsContext.manifest.expires_at_utc:'none',past,forecast,titanPreviewSettings().zone,window.innerWidth<=660].join('|');
 if(!force&&signature===unifiedSignature)return;unifiedSignature=signature;
 const rows=(history?.rows||[]).filter(s=>s.at>=start&&s.at<=now).map(s=>({...s,values:{...s.values,spread:finite(s.values.temperature_c)&&finite(s.values.dewpoint_c)?s.values.temperature_c-s.values.dewpoint_c:null}}));
 const models=eligible?obsContext.rows.map(modelSample).filter(s=>s.at>=now&&s.at<end).sort((a,b)=>a.at-b.at):[];
 unifiedState={rows,models,now,start,end};
 const scrub=el('unified-time-slider');if(scrub){scrub.max=String(Math.floor((end-start)/60000));scrub.disabled=!rows.length&&!models.length;}
 const advancedOpen=!!mount.querySelector('#unified-secondary')?.open;
 mount.replaceChildren();
 const status=el('unified-status');if(status)status.textContent=(history?rows.length+' AWOS samples':'AWOS history unavailable')+' · '+(models.length?models.length+' eligible future model hours':'No eligible future model guidance')+' · '+titanPreviewSettings().zone;
 const core=[
 [tracks[0],rows,models,'Solid: AWOS · dashed: model'],
 [tracks[1],rows,models,'AWOS 2-min speed / source gust vs model output; intervals differ'],
 [['Wind direction (°)',[['direction','AWOS raw bearing / model bearing','wind']],true],rows,models,'Green: AWOS raw bearing (reference unverified); cyan: model bearing; no angular comparison'],
 [['Temperature − dewpoint (°C)',[['spread','T − Td','dew']]],rows,models,'Solid: AWOS · dashed: model'],
 [tracks[4],rows,[],'Observed only; model RH not supplied by this payload'],
 [tracks[5],rows,[],'AWOS source current-hour amount; not summed'],
 [['Model precipitation (mm/output h)',[['model_rain','Model rainfall','rain']]],[],models,'Model output-hour accumulation; distinct from AWOS'],
 [tracks[3],rows,[],'AWOS altimeter setting; not confirmed QNH'],
 [['Model pressure (hPa)',[['model_pressure','Model pressure','pressure']]],[],models,'Definition not reconciled with AWOS; separate scales'],
 [['Model cloud cover (%) · not ceiling',[['cloud_low','Low','rain'],['cloud_mid','Mid','pressure'],['cloud_high','High','wind']]],[],models,'Model only']
 ];
 const secondary=document.createElement('details');secondary.id='unified-secondary';secondary.open=advancedOpen;const heading=document.createElement('summary');heading.textContent='Additional tracks · humidity, pressure, cloud cover and T−Td';secondary.append(heading);
 for(const [i,[track,o,m,note]] of core.entries())([0,1,2,5,6].includes(i)?mount:secondary).append(plot(o,start,end,track,m,{now,note}));
 mount.append(secondary);
 selectUnifiedTime(selectedTime!==null&&selectedTime>=start&&selectedTime<=end?selectedTime:rows.length?rows[rows.length-1].at:models.length?models[0].at:now);
}
root.syncUnifiedForecastTime=t=>{if(unifiedState&&Number.isFinite(t)&&t>unifiedState.now&&t>=unifiedState.start&&t<=unifiedState.end)selectUnifiedTime(t,true);};
root.refreshUnifiedMeteogram=()=>renderMeteogram(true);
function paintMetrics(mount,summary,rows,{compact=false,sparks=false}={}){
 if(!mount)return;mount.replaceChildren();
 for(const m of (compact?summary.metrics.slice(0,4):summary.metrics)){
  const item=document.createElement('div');item.className='obs-metric evolution-metric';item.dataset.metric=m.key;
  const name=document.createElement('span');name.textContent=m.label+' · '+m.minutes+' min';
  const n=document.createElement('strong'),r=m.result;
  n.textContent=r?(r.difference>0?'+':'')+r.difference.toFixed(m.key==='direction'?0:1)+' '+m.unit:'—';
  const note=document.createElement('small');note.className='evolution-endpoints';
  if(r){const f=v=>v.toFixed(m.key==='direction'?0:1);note.textContent=f(r.from)+' → '+f(r.to)+(m.key==='direction'?'°':'')+' · '+r.elapsedMinutes.toFixed(0)+' min';n.title='Endpoint difference, '+stamp(r.fromAt)+' → '+stamp(r.toAt);}
  else note.textContent=summary.state==='recent'?'No matching valid endpoints':'No recent sample';
  item.append(name,n,note);
  const segments=sparks?sparkSeries(rows,m):[];
  if(segments.length){
   const pts=segments.flat(),lo=Math.min(...pts.map(p=>p.value)),hi=Math.max(...pts.map(p=>p.value)),ns='http://www.w3.org/2000/svg';
   const svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox','0 0 120 25');svg.setAttribute('aria-hidden','true');svg.classList.add('evolution-spark');
   const x=p=>2+116*(p.at-r.fromAt)/(r.toAt-r.fromAt),y=p=>hi===lo?12.5:23-21*(p.value-lo)/(hi-lo);
   for(const seg of segments){const path=document.createElementNS(ns,'path');path.setAttribute('d',seg.map((p,i)=>(i?'L':'M')+x(p).toFixed(2)+' '+y(p).toFixed(2)).join(' ')+(seg.length===1?' h0.8':''));path.setAttribute('class','awos-history-line '+m.cls);svg.append(path);}
   item.append(svg);
  }
  mount.append(item);
 }
}
function evolutionStatus(summary,rows){
 const count=summary.metrics.filter(m=>m.result).length;
 return summary.state==='empty'?'No AWOS samples in the selected window.':summary.state==='stale'?'Latest AWOS sample stale — tendencies withheld · last '+stamp(summary.latestAt):'Last '+stamp(summary.latestAt)+' · '+count+'/6 endpoint pairs available · '+rows.length+' samples. Changes are descriptive, not event detection.';
}
function paintEvolution(rows,now){
 const summary=evolution(rows,now);
 for(const [tab,mount,status,opts] of [
  ['tab-intel','brief-history-tracks','brief-history-status',{compact:true,sparks:true}],
  ['tab-nowcast','nowcast-evolution-metrics','nowcast-evolution-status',{}]
 ]){
  if(!el(tab)?.classList.contains('active'))continue;
  paintMetrics(el(mount),summary,rows,opts);if(el(status))el(status).textContent=evolutionStatus(summary,rows);
 }
 if(el('tab-observations')?.classList.contains('active'))paintMetrics(el('awos-history-tendency'),summary,rows);
}
function paint(){
 if(!data)return;
 const now=Date.now();if(now-data.generated>600000){clear('History retrieval expired — trends withheld.');return;}
 const start=now-data.hours*HOUR,rows=data.rows.filter(s=>s.at>=start&&s.at<=now);
 paintEvolution(rows,now);
 if(!el('tab-observations')?.classList.contains('active')){renderMeteogram();return;}
 const mount=el('awos-history-tracks');mount.replaceChildren();
 const axis=el('awos-history-axis-zone');if(axis)axis.textContent=titanPreviewSettings().zone;
 const reports=data.reports.filter(r=>r.at>=start&&r.at<=now);
 const latest=rows[rows.length-1];
 el('awos-history-status').textContent=rows.length?rows.length+' unique samples · last '+stamp(latest.at)+' · '+(now-latest.at>300000?'latest sample stale':'recent sample')+' · '+data.hours+' h window':'No samples collected yet in this window.';
 if(el('tab-observations')?.classList.contains('active'))for(const track of tracks)mount.append(plot(rows,start,now,track));
 const out=el('awos-history-reports');out.replaceChildren();
 if(!reports.length)out.textContent='No reports in this window.';
 for(const r of reports){const p=document.createElement('pre');p.textContent=stamp(r.at)+' · '+r.text;out.append(p);}
 renderMeteogram();
}
async function refresh(){
 if(!visible()||controller)return;
 const hours=Number(el('awos-history-hours').value);
 const raw=document.querySelector('meta[name="titan-awos-proxy"]')?.content;
 let endpoint;try{const u=new URL(raw,location.origin);if(u.protocol!=='https:'||u.pathname!=='/awos'||u.username||u.password)throw Error('endpoint');u.pathname='/awos-history';u.search='hours='+hours;endpoint=u.href;}catch(_){clear('Hosted AWOS history is not configured.');return;}
 const token=++sequence,abort=new AbortController();controller=abort;lastRequest=Date.now();const deadline=setTimeout(()=>abort.abort(),12000);
 try{
  const response=await fetch(endpoint,{signal:abort.signal,credentials:'omit',cache:'no-store',redirect:'error'});
  if(token!==sequence)return;
  if(response.status===503){clear('Rolling collection is not enabled yet. Live AWOS remains separate.');return;}
  if(!response.ok)throw Error('history unavailable');
  const result=parseHistory(await response.json(),hours,Date.now(),TitanObservation);
  if(token!==sequence||!visible())return;data=result;paint();
 }catch(_){if(token===sequence)clear('AWOS history unavailable — trends withheld.');}
 finally{clearTimeout(deadline);if(token===sequence)controller=null;}
}
function stop(){sequence++;if(controller){controller.abort();lastRequest=0;}controller=null;}
function schedule(){if(!visible()){stop();return;}if(data)paint();else renderMeteogram();if(Date.now()-lastRequest>=300000)refresh();}
function setup(){
 if(!el('awos-history-hours'))return;
 el('nowcast-evolution-open')?.addEventListener('click',()=>{const dialog=el('nowcast-evolution');if(dialog&&!dialog.open){dialog.showModal();schedule();}});
 el('awos-track-select')?.addEventListener('change',e=>{el('awos-history-tracks').dataset.track=e.target.value;});
 const change=e=>{const v=e.target.value;el('awos-history-hours').value=v;if(el('unified-history-hours'))el('unified-history-hours').value=v;stop();clear('Retrieving selected history window…');refresh();};
 el('awos-history-hours').addEventListener('change',change);el('unified-history-hours')?.addEventListener('change',change);
 el('unified-history-refresh')?.addEventListener('click',()=>{stop();refresh();});
 el('unified-now')?.addEventListener('click',()=>selectUnifiedTime(unifiedState?.rows.at(-1)?.at??Date.now()));
 el('unified-time-slider')?.addEventListener('input',e=>{if(unifiedState)selectUnifiedTime(unifiedState.start+Number(e.target.value)*60000);});
 window.addEventListener('resize',()=>renderMeteogram());
 window.addEventListener('titan-preview-settings',()=>{if(data)paint();renderMeteogram(true);});
 el('awos-history-refresh').addEventListener('click',()=>{stop();refresh();});
 document.addEventListener('visibilitychange',schedule);
 const watch=new MutationObserver(schedule);for(const id of ['tab-intel','tab-observations','tab-meteogram','tab-nowcast']){const p=el(id);if(p)watch.observe(p,{attributes:true,attributeFilter:['class']});}
 timer=setInterval(()=>{if(visible()){if(data&&Date.now()-data.generated>600000)clear('History retrieval expired — trends withheld.');else if(data)paint();schedule();}},30000);
 window.addEventListener('pagehide',stop);window.addEventListener('pageshow',schedule);
 schedule();
}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',setup);else setup();
})(typeof globalThis!=='undefined'?globalThis:this);


