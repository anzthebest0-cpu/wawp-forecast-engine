/* Report evidence inventory. No model scoring or forecast production. */
(function(root){
'use strict';
const H=3600000;
const extents={regional:[110,132,-10,5],sulawesi:[119,128,-8,0],kolaka:[120.5,123.5,-6,-3]};
const epoch=v=>typeof v==='number'?v:Date.parse(v);
const wita=v=>Number.isFinite(epoch(v))?new Date(epoch(v)+8*H).toISOString().slice(0,16).replace('T',' ')+' WITA':'Unknown';
const local=v=>new Date(v+8*H).toISOString().slice(0,16);
function period(start,end){
 const a=Date.parse(start+'+08:00'),b=Date.parse(end+'+08:00');
 if(!/^\d{4}-\d\d-\d\dT\d\d:\d\d$/.test(start)||!/^\d{4}-\d\d-\d\dT\d\d:\d\d$/.test(end)||!Number.isFinite(a)||!Number.isFinite(b)||a>=b||local(a)!==start||local(b)!==end)return null;
 return {start_utc:new Date(a).toISOString(),end_utc:new Date(b).toISOString()};
}
function range(c){
 const t=epoch(c.valid_utc||c.observation_utc),a=epoch(c.valid_start_utc),b=epoch(c.valid_end_utc);
 return Number.isFinite(t)?[t,t]:Number.isFinite(a)&&Number.isFinite(b)?[a,b]:null;
}
function overlaps(c,p){const t=range(c);return !!(p&&t&&t[0]<=epoch(p.end_utc)&&t[1]>=epoch(p.start_utc));}
function comparison(a,b,sequence=false){
 const warnings=[];
 const check=(key,label)=>{const x=a[key],y=b[key];if(x==null||y==null||x===''||y==='')warnings.push(label+' not verified');else if(JSON.stringify(x)!==JSON.stringify(y))warnings.push(label+' differs');};
 check('product','Diagnostic');check('unit','Units');check('domain','Domain');check('scale','Color / axis scale');check('extent','Map extent');check('legend','Legend');
 if(sequence){const x=range(a),y=range(b);if(!x||!y||x[0]>=y[0])warnings.push('Time sequence not strictly increasing');}
 else if(JSON.stringify(range(a))!==JSON.stringify(range(b))||!range(a))warnings.push('Valid time differs or is unknown');
 const window=c=>Array.isArray(c.window_utc)&&c.window_utc.length===2?sequence?epoch(c.window_utc[1])-epoch(c.window_utc[0]):c.window_utc:null;
 if(JSON.stringify(window(a))!==JSON.stringify(window(b)))warnings.push('Accumulation window differs');
 if(a.product==='rain'&&(!window(a)||!window(b)))warnings.push('Accumulation window not verified');
 if(a.kind!==b.kind)warnings.push('Evidence type differs');
 if(a.init_utc!==b.init_utc)warnings.push('Initialization differs');
 if(/cape|cin/i.test(a.product)&&a.model!==b.model)warnings.push('Model-specific instability definitions may differ');
 return warnings;
}
function metadata(c){
 const t=range(c),valid=t?(t[0]===t[1]?wita(t[0]):wita(t[0])+' – '+wita(t[1])):'Unknown — verify printed chart';
 return [c.kind||'Unclassified',c.provider||c.source||'Unknown source',c.model?'Model '+c.model:null,'Init '+wita(c.init_utc),'Valid '+valid,'Units '+(c.unit||'unknown'),'Domain '+(c.domain||'unknown'),c.window_utc?.length===2?'Window '+c.window_utc.map(wita).join(' – '):null,'Scale '+(c.scale||'unverified'),c.qc?.length?'Experimental QC mask present':null].filter(Boolean).join(' · ');
}
function spatialEntries(catalog,base){
 if(!catalog?.comparisons)return [];
 return catalog.comparisons.flatMap(g=>g.panels.flatMap(p=>{
  const product=catalog.products?.[g.product]||{},url=new URL(p.path,base);
  if(url.origin!==new URL(base).origin||!/\.(png|webp|jpe?g)$/i.test(url.pathname))return [];
  return [{id:url.href,title:(catalog.labels?.[p.model]||p.model)+' · '+(product.title||g.product),source:url.href,provider:'TITAN spatial research',model:p.model,product:g.product,domain:g.domain,unit:product.unit||null,valid_utc:g.valid_utc,window_utc:g.window_utc,init_utc:p.init_utc,kind:g.product==='refc'?'Simulated model product':'Model guidance (research)',section:'diagnosis',scale:p.scale??product.scale??(p.renderer?'Fixed product scale · '+g.product+' · renderer '+JSON.stringify(p.renderer):null),extent:p.extent??(p.renderer?extents[g.domain]??null:null),legend:p.legend??(p.renderer?'Native product legend · '+g.product+' · renderer '+JSON.stringify(p.renderer):null),renderer:p.renderer??null,panel_sha256:p.sha256??null,dimensions:p.dimensions,qc:p.qc,context:'Research snapshot; not live operational guidance.'}];
 }));
}
const definitions=[
 ['wind','Wind and gust','kt',[['Wind','windData'],['Gust','gustData']],0,null],
 ['hourly-rain','Hourly model precipitation','mm',[['Rain','rainData']],0,null],
 ['temperature','Temperature and dewpoint','°C',[['Temperature','tempData'],['Dewpoint','dewData']],null,null],
 ['cloud','Cloud cover (not ceiling)','%',[['Low','lowCloudData'],['Mid','midCloudData'],['High','highCloudData']],0,100],
 ['pressure','Model pressure','hPa',[['Pressure','pressureData']],null,null],
 ['ttd','Temperature − dewpoint','°C',[['T − Td','ttdData']],null,null]
];
function pointEntries(data,p){
 if(!data?.manifest||!p)return [];
 const a=epoch(p.start_utc),b=epoch(p.end_utc),m=data.manifest;
 return definitions.flatMap(([product,title,unit,keys,min,max])=>{
  const series=keys.map(([name,key])=>({name,values:(data.chartData[key]||[]).filter(([x])=>x>=a&&x<=b).map(([x,y])=>[x,y===null||y===''||!Number.isFinite(Number(y))?null:Number(y)])}));
  const times=series.flatMap(s=>s.values.map(x=>x[0])),numbers=series.flatMap(s=>s.values.map(x=>x[1]).filter(Number.isFinite));
  if(!times.length||!numbers.length)return [];
  const lo=min??Math.floor(Math.min(...numbers)),hi=max??Math.max(lo+1,Math.ceil(Math.max(...numbers)));
  const start=new Date(Math.min(...times)).toISOString(),end=new Date(Math.max(...times)).toISOString();
  return [{id:'point:'+product+':'+m.rows_sha256+':'+start+':'+end,title,unit,product,source:'TITAN point guidance',provider:'TITAN point guidance',model:'TITAN combined guidance',domain:'WAWP',kind:'Model guidance',section:'guidance',point:{as_of_utc:m.as_of_utc,rows_sha256:m.rows_sha256,models:m.models},valid_start_utc:start,valid_end_utc:end,scale:lo+' to '+hi+' '+unit,legend:keys.map(k=>k[0]).join(', '),extent:'WAWP point',context:'Report plot from current published point data; collection '+m.as_of_utc,series,lo,hi}];
 });
}
function pointImage(c){
 const canvas=document.createElement('canvas');canvas.width=960;canvas.height=420;
 const ctx=canvas.getContext('2d'),colors=['#0072b2','#d55e00','#009e73'],l=84,r=930,t=83,b=326;
 ctx.fillStyle='#fff';ctx.fillRect(0,0,960,420);ctx.fillStyle='#182b3a';ctx.font='bold 22px sans-serif';ctx.fillText(c.title+' ('+c.unit+')',24,32);ctx.font='15px sans-serif';ctx.fillText('TITAN model guidance · WAWP · WITA',24,56);
 const start=epoch(c.valid_start_utc),end=epoch(c.valid_end_utc),x=v=>start===end?(l+r)/2:l+(v-start)/(end-start)*(r-l),y=v=>b-(v-c.lo)/(c.hi-c.lo)*(b-t);
 for(let i=0;i<=4;i++){const v=c.lo+(c.hi-c.lo)*i/4,py=y(v);ctx.strokeStyle='#d9e0e5';ctx.beginPath();ctx.moveTo(l,py);ctx.lineTo(r,py);ctx.stroke();ctx.fillStyle='#182b3a';ctx.fillText(v.toFixed(1),12,py+5);}
 for(let i=0;i<=4;i++){const v=start+(end-start)*i/4,px=x(v);ctx.fillStyle='#182b3a';ctx.font='13px sans-serif';ctx.textAlign=i===0?'left':i===4?'right':'center';ctx.fillText(wita(v).slice(5,16),px,b+23);}ctx.textAlign='left';
 c.series.forEach((s,i)=>{ctx.strokeStyle=ctx.fillStyle=colors[i];ctx.lineWidth=3;ctx.fillRect(24+i*290,382,20,4);ctx.fillText(s.name,52+i*290,390);let previous=null;for(const [time,v] of s.values){if(v===null){previous=null;continue;}const px=x(time),py=y(v);if(c.product==='hourly-rain'){ctx.fillRect(px-4,py,8,b-py);}else{if(previous&&time-previous[0]<=H){ctx.beginPath();ctx.moveTo(x(previous[0]),y(previous[1]));ctx.lineTo(px,py);ctx.stroke();}ctx.beginPath();ctx.arc(px,py,3,0,2*Math.PI);ctx.fill();}previous=[time,v];}});
 return canvas.toDataURL('image/png');
}
const api={period,local,wita,range,overlaps,comparison,metadata,spatialEntries,pointEntries,pointImage};
if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.TitanReportEvidence=api;
})(typeof globalThis!=='undefined'?globalThis:this);
