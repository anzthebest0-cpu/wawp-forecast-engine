/* Compact briefing context. Presentation only; no data acquisition or warnings. */
(function(root){
'use strict';
const HOUR=3600000;
const makassar='Asia/Makassar';
const dayLabel=new Intl.DateTimeFormat('en-GB',{timeZone:makassar,day:'2-digit',month:'short'});
const hourLabel=new Intl.DateTimeFormat('en-GB',{timeZone:makassar,hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
function localTime(at,now=Date.now()){
 if(!Number.isFinite(at))return '—';
 const day=dayLabel.format(at);
 const clock=hourLabel.format(at);
 return day===dayLabel.format(now)?clock:day+' · '+clock;
}
function summarize(sample,rows,manifest,now,preview,observation){
 const recent=sample&&observation.age(sample.at,now,5).state==='recent'?sample:null;
 // A recent snapshot from the previous clock hour still has the previous
 // hour's partial counter. Never relabel that as current-hour rainfall.
 const rain=recent&&Math.floor(recent.at/HOUR)===Math.floor(now/HOUR)?preview.numeric(recent.values?.rain_current_hour_mm):null;
 const observedRain=rain!==null&&rain>=0?rain:null;
 const current=preview.pointStatus(manifest,Array.isArray(rows)&&rows.length>0,now)==='Current';
 const first=(Math.floor(now/HOUR)+1)*HOUR;
 const slots=Array.from({length:3},(_,i)=>{
  const at=first+i*HOUR,candidates=current?rows.filter(r=>r&&preview.epoch(r.Datetime)===at):[];
  const v=candidates.length===1?preview.numeric(candidates[0].Rain):null;
  return {at,rain:v!==null&&v>=0?v:null};
 });
 const complete=slots.every(s=>s.rain!==null),wet=slots.some(s=>s.rain!==null&&s.rain>0);
 let context='Rain comparison incomplete. Missing values are shown as dashes.';
 if(observedRain!==null&&complete){
  if(observedRain>0&&!wet)context='Rain observed this hour. The next 3 model hours are dry.';
  else if(observedRain===0&&wet)context='No rain so far this hour. Model shows rain ahead.';
  else if(observedRain>0&&wet)context='Rain observed this hour. Model shows rain ahead.';
  else context='No rain so far this hour. The next 3 model hours are dry.';
 }
 const match=current?observation.matchSurface(recent,rows,preview.epoch,now):null;
 return {observedRain,observedAt:recent?.at??null,slots,context,match,current};
}
function rainLabel(v){return v===null?'—':v>0&&v<0.1?'<0.1':v.toFixed(1);}
function render(mount,summary,preview){
 const now=Date.now();
 const get=id=>mount.querySelector('#'+id),write=(id,value)=>{const node=get(id);if(node&&node.textContent!==value)node.textContent=value;};
 write('brief-compare-rain',summary.observedRain===null?'—':rainLabel(summary.observedRain)+' mm');
 write('brief-compare-sensor-time',summary.observedAt===null?'AWOS snapshot unavailable':localTime(summary.observedAt,now)+' WITA');
 write('brief-compare-model-state',summary.current?'1-hour totals':'Model guidance unavailable');
 for(let i=0;i<summary.slots.length;i++){
  const s=summary.slots[i],time='brief-compare-model-time-'+i;
  write(time,localTime(s.at,now));
  get(time).title=preview.label(s.at,'WITA');
  write('brief-compare-model-rain-'+i,s.rain===null?'—':rainLabel(s.rain)+' mm');
 }
 write('brief-compare-context',summary.context);
 const match=summary.match;
 const pair=label=>match?.pairs.find(p=>p.label===label)?.difference??null;
 const delta=v=>v===null?'—':(v>0?'+':'')+v.toFixed(1)+' °C';
 write('brief-compare-temp',delta(pair('Temperature')));write('brief-compare-dew',delta(pair('Dewpoint')));
 write('brief-compare-match-time',match?'Model '+localTime(match.valid,now)+' · AWOS '+(match.offsetMinutes>=0?'+':'')+match.offsetMinutes.toFixed(0)+' min':'No eligible match');
}
const api={summarize,rainLabel,localTime,render};if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.TitanBriefComparison=api;
})(typeof globalThis!=='undefined'?globalThis:this);
