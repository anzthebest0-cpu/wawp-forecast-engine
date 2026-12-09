/* Compact shift-report numerical evidence. No calibration or forecast changes. */
(function(root){
'use strict';
const H=3600000;
const epoch=v=>typeof v==='number'?v:Date.parse(v);
const wita=v=>Number.isFinite(epoch(v))?new Date(epoch(v)+8*H).toISOString().slice(0,16).replace('T',' ')+' WITA':'—';
const local=v=>new Date(v+8*H).toISOString().slice(0,16);
function period(start,end){
 const a=Date.parse(start+'+08:00'),b=Date.parse(end+'+08:00');
 if(!/^\d{4}-\d\d-\d\dT\d\d:\d\d$/.test(start)||!/^\d{4}-\d\d-\d\dT\d\d:\d\d$/.test(end)||!Number.isFinite(a)||!Number.isFinite(b)||a>=b||local(a)!==start||local(b)!==end)return null;
 return {start_utc:new Date(a).toISOString(),end_utc:new Date(b).toISOString()};
}
const specs=[
 {id:'rain',field:'Rain',member:'Rainfall',label:'Hujan per jam',unit:'mm'},
 {id:'wind',field:'Wind',member:'Wind Speed',label:'Kecepatan angin',unit:'kt'},
 {id:'gust',field:'Gust',member:'Wind Gust',label:'Gust',unit:'kt'},
 {id:'temp',field:'Temperature',member:'Temperature',label:'Suhu',unit:'°C'}
];
function number(v){return (typeof v==='number'||typeof v==='string'&&v.trim()!=='')&&Number.isFinite(Number(v))?Number(v):null;}
function summarize(rows,members,review,toEpoch,manifest){
 if(!review||!manifest)return null;
 const start=epoch(review.start_utc),end=epoch(review.end_utc);
 const eligible=Object.keys(manifest.models||{});
 const selected=rows.map(r=>({r,t:toEpoch(r.Datetime)})).filter(({t})=>Number.isFinite(t)&&t>=start&&t<=end).sort((a,b)=>a.t-b.t);
 if(!selected.length)return null;
 const points=specs.map(spec=>{
  const series=selected.map(({r,t})=>{
   const values=Object.fromEntries(eligible.flatMap(m=>{const v=number(members?.[spec.member]?.[m]?.[r.Datetime]);return v===null?[]:[[m,v]];}));
   const nums=Object.values(values),guidance=number(r[spec.field]);
   return {valid_utc:new Date(t).toISOString(),guidance,members:values,count:nums.length,min:nums.length>=2?Math.min(...nums):null,max:nums.length>=2?Math.max(...nums):null};
  });
  const g=series.filter(x=>x.guidance!==null),counts=series.map(x=>x.count),pairs=series.filter(x=>x.count>=2),widest=pairs.reduce((best,x)=>!best||x.max-x.min>best.max-best.min?x:best,null),peak=g.reduce((best,x)=>!best||x.guidance>best.guidance?x:best,null);
  return {...spec,series,range:g.length?[Math.min(...g.map(x=>x.guidance)),Math.max(...g.map(x=>x.guidance))]:null,peak,matched_hours:pairs.length,guidance_hours:g.length,model_count_range:[Math.min(...counts),Math.max(...counts)],widest};
 });
 return {valid_start_utc:new Date(selected[0].t).toISOString(),valid_end_utc:new Date(selected.at(-1).t).toISOString(),slots:selected.length,member_status:members?'matching snapshot':'unavailable / mismatched snapshot',as_of_utc:manifest.as_of_utc,rows_sha256:manifest.rows_sha256,points};
}
const escape=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function visualization(summary,id){
 const p=summary?.points.find(x=>x.id===id);if(!p||!p.series.some(x=>x.guidance!==null||x.count))return '';
 const W=700,Ht=220,l=54,r=680,t=20,b=165, times=p.series.map(x=>epoch(x.valid_utc)),start=times[0],end=times.at(-1);
 const nums=p.series.flatMap(x=>[x.guidance,...Object.values(x.members)].filter(Number.isFinite));
 const lo=id==='temp'?Math.floor(Math.min(...nums)):Math.min(0,Math.floor(Math.min(...nums))),hi=Math.max(lo+1,Math.ceil(Math.max(...nums)));
 const x=v=>start===end?(l+r)/2:l+(v-start)/(end-start)*(r-l),y=v=>b-(v-lo)/(hi-lo)*(b-t);
 const names=[...new Set(p.series.flatMap(s=>Object.keys(s.members)))];
 const path=get=>{let d='',prior=null;for(const s of p.series){const v=get(s),at=epoch(s.valid_utc);if(!Number.isFinite(v)){prior=null;continue;}d+=(prior!==null&&at-prior<=H?' L':' M')+x(at).toFixed(2)+' '+y(v).toFixed(2);prior=at;}return d;};
 const dots=get=>p.series.flatMap(s=>Number.isFinite(get(s))?['<circle cx="'+x(epoch(s.valid_utc))+'" cy="'+y(get(s))+'" r="2.5" fill="#173e65"/>']:[]).join('');
 const grid=Array.from({length:5},(_,i)=>{const v=lo+(hi-lo)*i/4,py=y(v);return '<path d="M'+l+' '+py+' H'+r+'" stroke="#dce3e8"/><text x="46" y="'+(py+4)+'" text-anchor="end">'+v.toFixed(1)+'</text>';}).join('');
 const ticks=[...new Set([0,Math.floor((times.length-1)/2),times.length-1])].map((i,j,a)=>'<text x="'+x(times[i])+'" y="185" text-anchor="'+(j===0?'start':j===a.length-1?'end':'middle')+'">'+escape(wita(times[i]).slice(5,16))+'</text>').join('');
 const spread=p.series.filter(s=>s.count>=2).map(s=>'<path d="M'+x(epoch(s.valid_utc))+' '+y(s.min)+' V'+y(s.max)+'" stroke="#b3cce1" stroke-width="7" opacity=".8"/>').join('');
 const traces=names.map(m=>'<path d="'+path(s=>s.members[m])+'" stroke="#8593a1" stroke-width="1" fill="none" opacity=".8"/>').join('');
 const label=id==='gust'?'Wind gust':p.label;
 const caption=id==='gust'?'<em lang="en">Wind gust</em>':escape(label);
 const modelNames=names.length?escape(names.join(', ')):'Data tiap model belum tersedia.';
 return '<figure class="spread-figure"><svg viewBox="0 0 '+W+' '+Ht+'" role="img" aria-label="'+escape(label+' — panduan dan sebaran model')+'" xmlns="http://www.w3.org/2000/svg"><rect width="700" height="220" fill="white"/><g font-size="12" font-family="sans-serif" fill="#243746">'+grid+spread+traces+'<path d="'+path(s=>s.guidance)+'" stroke="#173e65" stroke-width="3" fill="none"/>'+dots(s=>s.guidance)+ticks+'<text x="54" y="208">WITA · '+escape(p.unit)+' · gelap: TITAN · abu-abu: tiap model · biru muda: rentang model</text></g></svg><figcaption>'+caption+' · '+p.matched_hours+' dari '+summary.slots+' jam memiliki data dari sedikitnya dua model. '+modelNames+'</figcaption></figure>';
}
const api={period,local,wita,summarize,visualization};
if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.TitanReportEvidence=api;
})(typeof globalThis!=='undefined'?globalThis:this);
