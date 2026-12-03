/* Compact briefing context. Presentation only; no data acquisition or warnings. */
(function(root){
'use strict';
const HOUR=3600000;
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
 let context='Rainfall context incomplete — unavailable values are not zero.';
 if(observedRain!==null&&complete){
  if(observedRain>0&&!wet)context='Rain recorded so far this hour; the next three model outputs are zero.';
  else if(observedRain===0&&wet)context='No rain recorded so far this hour; future model outputs include rain.';
  else if(observedRain>0&&wet)context='Rain recorded so far this hour; future model outputs also include rain.';
  else context='No rain recorded so far this hour; the next three model outputs are zero.';
 }
 const match=current?observation.matchSurface(recent,rows,preview.epoch,now):null;
 return {observedRain,observedAt:recent?.at??null,slots,context,match,current};
}
function rainLabel(v){return v===null?'—':v>0&&v<0.1?'<0.1':v.toFixed(1);}
function render(mount,summary,preview){
 const get=id=>mount.querySelector('#'+id),write=(id,value)=>{const node=get(id);if(node&&node.textContent!==value)node.textContent=value;};
 write('brief-compare-rain',summary.observedRain===null?'—':rainLabel(summary.observedRain)+' mm');
 write('brief-compare-sensor-time',summary.observedAt===null?'No recent live AWOS snapshot':preview.label(summary.observedAt,'WITA'));
 write('brief-compare-model-state',summary.current?'Current point guidance · mm/output h':'Current point guidance unavailable');
 for(let i=0;i<summary.slots.length;i++){
  const s=summary.slots[i];write('brief-compare-model-time-'+i,preview.label(s.at,'WITA',true));write('brief-compare-model-rain-'+i,s.rain===null?'—':rainLabel(s.rain)+' mm');
 }
 write('brief-compare-context',summary.context);
 const match=summary.match;
 const pair=label=>match?.pairs.find(p=>p.label===label)?.difference??null;
 const delta=v=>v===null?'—':(v>0?'+':'')+v.toFixed(1)+' °C';
 write('brief-compare-temp',delta(pair('Temperature')));write('brief-compare-dew',delta(pair('Dewpoint')));
 write('brief-compare-match-time',match?'Model '+preview.label(match.valid,'WITA',true)+' · sensor offset '+(match.offsetMinutes>=0?'+':'')+match.offsetMinutes.toFixed(0)+' min':'No eligible near-hour match');
}
const api={summarize,rainLabel,render};if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.TitanBriefComparison=api;
})(typeof globalThis!=='undefined'?globalThis:this);
