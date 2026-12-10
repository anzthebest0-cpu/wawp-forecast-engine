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
 {id:'temp',field:'Temperature',member:'Temperature',label:'Suhu udara',unit:'°C'},
 {id:'dir',field:'Wind Dir.',member:'Wind Dir.',label:'Arah angin',unit:'°',circular:true}
];
function number(v){return (typeof v==='number'||typeof v==='string'&&v.trim()!=='')&&Number.isFinite(Number(v))?Number(v):null;}
const extras=[
 {id:'dew',field:'Dewpoint',member:'Dewpoint',label:'Titik embun',unit:'°C'},
 {id:'spread',field:'Temperature',member:'Temperature',label:'Selisih suhu dan titik embun',unit:'°C',derived:true},
 {id:'rh',field:'Humidity',member:'Humidity',label:'Kelembapan relatif model',unit:'%'},
 {id:'pressure',field:'Pressure',member:'Pressure',label:'Tekanan model',unit:'hPa'},
 {id:'cloud-low',field:'Low Clouds',member:'Low Clouds',label:'Tutupan awan rendah',unit:'%'},
 {id:'cloud-mid',field:'Mid Clouds',member:'Mid Clouds',label:'Tutupan awan menengah',unit:'%'},
 {id:'cloud-high',field:'High Clouds',member:'High Clouds',label:'Tutupan awan tinggi',unit:'%'}
];
const chartIds=[...specs.map(s=>s.id),...extras.map(s=>s.id),'awos','integrated'];
const REPORT_MODES=Object.freeze({ringkas:3,lengkap:6,khusus:10});
function reportMode(value){return typeof value==='string'&&Object.hasOwn(REPORT_MODES,value)?value:'ringkas';}
function visualLimit(mode){return REPORT_MODES[reportMode(mode)];}
function chartSelection(value,mode){return [...new Set((Array.isArray(value)?value:[value]).filter(v=>chartIds.includes(v)))].slice(0,visualLimit(mode));}
const direction=(v,speed)=>{const n=number(v),w=number(speed);return n!==null&&n>=0&&n<=360&&w!==null&&w>0?n%360:null;};
function circular(values){
 if(!values.length)return null;
 const a=values.map(v=>((v%360)+360)%360).sort((x,y)=>x-y);
 const x=a.reduce((sum,v)=>sum+Math.cos(v*Math.PI/180),0)/a.length,y=a.reduce((sum,v)=>sum+Math.sin(v*Math.PI/180),0)/a.length;
 const resultant=Math.min(1,Math.hypot(x,y));
 let gap=-1,index=0;for(let i=0;i<a.length;i++){const d=(i===a.length-1?a[0]+360:a[i+1])-a[i];if(d>gap){gap=d;index=i;}}
 const mean=(Math.atan2(y,x)*180/Math.PI+360)%360;
 return {mean:resultant<1e-10?null:mean>360-1e-10?0:mean,resultant,arc:{start:a[(index+1)%a.length],end:a[index],width:360-gap}};
}
function scalar(spec,raw,dew){
 const n=number(raw);
 if(n===null)return null;
 if(spec.derived){const d=number(dew);return d===null||d>n?null:n-d;}
 if(spec.unit==='%'&&(n<0||n>100))return null;
 return n;
}
function summarize(rows,members,review,toEpoch,manifest){
 if(!review||!manifest)return null;
 const start=epoch(review.start_utc),end=epoch(review.end_utc);
 const eligible=Object.keys(manifest.models||{});
 const selected=rows.map(r=>({r,t:toEpoch(r.Datetime)})).filter(({t})=>Number.isFinite(t)&&t>=start&&t<=end).sort((a,b)=>a.t-b.t);
 if(!selected.length)return null;
 const points=[...specs,...extras].map(spec=>{
  const series=selected.map(({r,t})=>{
   const values=Object.fromEntries(eligible.flatMap(m=>{const raw=members?.[spec.member]?.[m]?.[r.Datetime];const v=spec.circular?direction(raw,members?.['Wind Speed']?.[m]?.[r.Datetime]):scalar(spec,raw,members?.Dewpoint?.[m]?.[r.Datetime]);return v===null?[]:[[m,v]];}));
   const nums=Object.values(values),guidance=spec.circular?direction(r[spec.field],r.Wind):scalar(spec,r[spec.field],r.Dewpoint);
   const base={valid_utc:new Date(t).toISOString(),guidance,members:values,count:nums.length};
   return spec.circular?{...base,circular:nums.length>=2?circular(nums):null}:{...base,min:nums.length>=2?Math.min(...nums):null,max:nums.length>=2?Math.max(...nums):null};
  });
  const g=series.filter(x=>x.guidance!==null),counts=series.map(x=>x.count),pairs=series.filter(x=>x.count>=2);
  if(spec.circular){const widest=pairs.reduce((best,x)=>!best||x.circular.arc.width>best.circular.arc.width?x:best,null);return {...spec,series,circular_guidance:circular(g.map(x=>x.guidance)),range:null,peak:null,matched_hours:pairs.length,guidance_hours:g.length,model_count_range:[Math.min(...counts),Math.max(...counts)],widest};}
  const widest=pairs.reduce((best,x)=>!best||x.max-x.min>best.max-best.min?x:best,null),peak=g.reduce((best,x)=>!best||x.guidance>best.guidance?x:best,null);
  return {...spec,series,range:g.length?[Math.min(...g.map(x=>x.guidance)),Math.max(...g.map(x=>x.guidance))]:null,peak,matched_hours:pairs.length,guidance_hours:g.length,model_count_range:[Math.min(...counts),Math.max(...counts)],widest};
 });
 return {valid_start_utc:new Date(selected[0].t).toISOString(),valid_end_utc:new Date(selected.at(-1).t).toISOString(),slots:selected.length,member_status:members?'matching snapshot':'unavailable / mismatched snapshot',as_of_utc:manifest.as_of_utc,rows_sha256:manifest.rows_sha256,points:points.slice(0,specs.length),extra_points:points.slice(specs.length)};
}
const escape=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function visualization(summary,id){
 const p=[...(summary?.points??[]),...(summary?.extra_points??[])].find(x=>x.id===id);if(!p||!p.series.some(x=>x.guidance!==null||x.count))return '';
 const W=700,Ht=220,l=54,r=680,t=20,b=165, times=p.series.map(x=>epoch(x.valid_utc)),start=times[0],end=times.at(-1);
 const nums=p.series.flatMap(x=>[x.guidance,...Object.values(x.members)].filter(Number.isFinite));
 const lo=id==='dir'?0:['temp','dew','pressure'].includes(id)?Math.floor(Math.min(...nums)):Math.min(0,Math.floor(Math.min(...nums))),hi=id==='dir'?360:p.unit==='%'?100:Math.max(lo+1,Math.ceil(Math.max(...nums)));
 const x=v=>start===end?(l+r)/2:l+(v-start)/(end-start)*(r-l),y=v=>b-(v-lo)/(hi-lo)*(b-t);
 const names=[...new Set(p.series.flatMap(s=>Object.keys(s.members)))];
 const path=get=>{let d='',prior=null,last=null;for(const s of p.series){const v=get(s),at=epoch(s.valid_utc);if(!Number.isFinite(v)){prior=null;continue;}d+=(prior!==null&&at-prior<=H&&(id!=='dir'||Math.abs(v-last)<=180)?' L':' M')+x(at).toFixed(2)+' '+y(v).toFixed(2);prior=at;last=v;}return d;};
 const dots=get=>p.series.flatMap(s=>Number.isFinite(get(s))?['<circle cx="'+x(epoch(s.valid_utc))+'" cy="'+y(get(s))+'" r="2.5" fill="#173e65"/>']:[]).join('');
 const grid=Array.from({length:5},(_,i)=>{const v=lo+(hi-lo)*i/4,py=y(v);return '<path d="M'+l+' '+py+' H'+r+'" stroke="#dce3e8"/><text x="46" y="'+(py+4)+'" text-anchor="end">'+v.toFixed(1)+'</text>';}).join('');
 const ticks=[...new Set([0,Math.floor((times.length-1)/2),times.length-1])].map((i,j,a)=>'<text x="'+x(times[i])+'" y="185" text-anchor="'+(j===0?'start':j===a.length-1?'end':'middle')+'">'+escape(wita(times[i]).slice(5,16))+'</text>').join('');
 const segment=(s,a,b)=>'<path d="M'+x(epoch(s.valid_utc))+' '+y(a)+' V'+y(b)+'" stroke="#b3cce1" stroke-width="7" opacity=".8" stroke-linecap="round"/>';
 const spread=p.series.filter(s=>s.count>=2).map(s=>{if(id!=='dir')return segment(s,s.min,s.max);const a=s.circular.arc;return a.start<=a.end?segment(s,a.start,a.end):segment(s,a.start,360)+segment(s,0,a.end);}).join('');
 const traces=names.map(m=>'<path d="'+path(s=>s.members[m])+'" stroke="#8593a1" stroke-width="1" fill="none" opacity=".8"/>'+(id==='dir'?p.series.filter(s=>Number.isFinite(s.members[m])).map(s=>'<circle cx="'+x(epoch(s.valid_utc))+'" cy="'+y(s.members[m])+'" r="1.7" fill="#8593a1"/>').join(''):'')).join('');
 const label=id==='gust'?'Wind gust':p.label;
 const caption=id==='gust'?'<em lang="en">Wind gust</em>':escape(label);
 const modelNames=names.length?escape(names.join(', ')):'Data tiap model belum tersedia.';
 return '<figure class="spread-figure"><svg viewBox="0 0 '+W+' '+Ht+'" role="img" aria-label="'+escape(label+' — panduan dan sebaran model')+'" xmlns="http://www.w3.org/2000/svg"><rect width="700" height="220" fill="white"/><g font-size="12" font-family="sans-serif" fill="#243746">'+grid+spread+traces+'<path d="'+path(s=>s.guidance)+'" stroke="#173e65" stroke-width="3" fill="none"/>'+dots(s=>s.guidance)+ticks+'<text x="54" y="208">WITA · '+escape(p.unit)+' · gelap: TITAN · abu-abu: tiap model · biru muda: '+(id==='dir'?'busur arah':'rentang model')+'</text></g></svg><figcaption>'+caption+' · '+p.matched_hours+' dari '+summary.slots+' jam memiliki data dari sedikitnya dua model. '+modelNames+'</figcaption></figure>';
}
const api={period,local,wita,summarize,visualization,chartSelection,circular,reportMode,visualLimit};
if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.TitanReportEvidence=api;
})(typeof globalThis!=='undefined'?globalThis:this);
