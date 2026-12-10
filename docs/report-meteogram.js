/* Frozen report meteograms using existing validated observations and eligible model slots. */
(function(root){
'use strict';
const H=3600000;
const E=typeof module!=='undefined'&&module.exports?require('./report-evidence.js'):root.TitanReportEvidence;
const finite=v=>typeof v==='number'&&Number.isFinite(v);
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const tracks=[
 {title:'Suhu dan titik embun (°C)',keys:[['temperature_c','temp','Suhu','#b44d16'],['dewpoint_c','dew','Titik embun','#116c91']]},
 {title:'Kecepatan angin dan gust (kt)',keys:[['wind_speed_kt','wind','Angin','#287353'],['gust_kt','gust','Gust','#804b93']]}
];
function dataset(report,id){
 if(!['awos','integrated'].includes(id))return null;
 const now=report.created,start=Date.parse(report.period?.start_utc),end=Date.parse(report.period?.end_utc),h=report.awosHistory;
 if(!finite(now)||!finite(start)||!finite(end)||start>=end)return null;
 const generated=Date.parse(h?.generated_at_utc);
 const obs=h?.source==='AWOSnet'&&finite(generated)&&generated<=now&&now-generated<=600000&&Array.isArray(h.rows)?h.rows.filter(r=>finite(r.at)&&r.at>=start&&r.at<=Math.min(end,now)).sort((a,b)=>a.at-b.at):[];
 const g=report.guidance,points=[...(g?.points||[]),...(g?.extra_points||[])];
 const model=id==='integrated'?Object.fromEntries(tracks.flatMap(t=>t.keys.map(([,k])=>[k,(points.find(p=>p.id===k)?.series||[]).map(s=>({at:Date.parse(s.valid_utc),v:s.guidance})).filter(s=>finite(s.at)&&s.at>now&&s.at>=start&&s.at<=end).sort((a,b)=>a.at-b.at)]))):{};
 const hasObs=obs.some(r=>tracks.some(t=>t.keys.some(([k])=>finite(r.values?.[k])))),hasModel=Object.values(model).some(rows=>rows.some(r=>finite(r.v)));
 if(!hasObs&&!(id==='integrated'&&hasModel))return null;
 return {now,start,end:id==='awos'?Math.min(end,now):end,obs,model,hasObs,hasModel,generated,hours:h?.window_hours};
}
function render(report,id){
 const d=dataset(report,id);if(!d||d.end<=d.start)return '';
 const W=700,HT=295,L=58,R=681,top=32,trackH=115;
 const x=t=>L+(t-d.start)/(d.end-d.start)*(R-L);
 const xy=(a,b)=>a.toFixed(2)+' '+b.toFixed(2);
 const line=(samples,y,color,dashed,maxGap)=>{
  let path='',dots='',prev=null;
  for(const s of samples){if(!finite(s.v)){prev=null;continue;}const px=x(s.at),py=y(s.v);path+=(prev!==null&&s.at-prev<=maxGap?' L':' M')+xy(px,py);dots+=' M'+xy(px,py)+' l.01 0';prev=s.at;}
  return '<path d="'+path+'" fill="none" stroke="'+color+'" stroke-width="2" '+(dashed?'stroke-dasharray="5 4"':'')+'/><path d="'+dots+'" stroke="'+color+'" stroke-width="'+(dashed?'4':'2.5')+'" stroke-linecap="round"/>';
 };
 const body=tracks.map((track,i)=>{
  const rows=track.keys.map(([k,m,label,color])=>({label,color,o:d.obs.map(r=>({at:r.at,v:r.values?.[k]})),m:d.model[m]||[]}));
  const values=rows.flatMap(r=>[...r.o,...r.m].map(s=>s.v).filter(finite)),min=values.length?Math.min(...values):0,max=values.length?Math.max(...values):1;
  const lo=i===1?0:Math.floor(min),hi=Math.max(lo+1,Math.ceil(max)),t=top+i*trackH,b=t+75;
  const y=v=>b-(v-lo)/(hi-lo)*(b-t);
  const grid=Array.from({length:4},(_,j)=>{const v=lo+(hi-lo)*j/3,py=y(v);return '<path d="M'+L+' '+py+' H'+R+'" stroke="#dce3e8"/><text x="49" y="'+(py+4)+'" text-anchor="end">'+v.toFixed(1)+'</text>';}).join('');
  const boundary=id==='integrated'&&d.now>d.start&&d.now<d.end?'<path d="M'+x(d.now)+' '+t+' V'+b+'" stroke="#536273" stroke-dasharray="3 3"/>':'';
  return '<text x="'+L+'" y="'+(t-10)+'" font-weight="bold">'+esc(track.title)+'</text>'+grid+boundary+rows.map(r=>line(r.o,y,r.color,false,600000)+line(r.m,y,r.color,true,H)).join('')+rows.map((r,j)=>'<text x="'+(L+j*200)+'" y="'+(b+17)+'" fill="'+r.color+'">'+esc(r.label)+'</text>').join('')+(!values.length?'<text x="350" y="'+(t+40)+'" text-anchor="middle">Data tidak tersedia</text>':'');
 }).join('');
 const ticks=[d.start,(d.start+d.end)/2,d.end].map((t,i)=>'<text x="'+x(t)+'" y="275" text-anchor="'+['start','middle','end'][i]+'">'+esc(E.wita(t).slice(5,16))+'</text>').join('');
 const caption=(id==='awos'?'Meteogram AWOS WAWP':'Meteogram pengamatan dan panduan model WAWP')+' · '+(d.hasObs?d.obs.length+' sampel AWOSnet; cache '+E.wita(d.generated):'Riwayat AWOS tidak tersedia')+(id==='integrated'?(d.hasModel?' · Panduan model hanya setelah waktu penyusunan; garis putus-putus.':' · Panduan model mendatang tidak tersedia.'):'')+' · Garis utuh: AWOS. Kecepatan angin AWOS rerata 2 menit; interval gust/model dapat berbeda. Celah data tidak diinterpolasi.';
 return '<figure class="report-meteogram"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 '+W+' '+HT+'" role="img" aria-label="'+esc(caption)+'"><rect width="'+W+'" height="'+HT+'" fill="white"/><g font-size="12" font-family="sans-serif" fill="#243746">'+body+ticks+'<text x="58" y="291">WITA</text></g></svg><figcaption>'+esc(caption)+'</figcaption></figure>';
}
const api={dataset,render};
if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.TitanReportMeteogram=api;
})(typeof globalThis!=='undefined'?globalThis:this);
