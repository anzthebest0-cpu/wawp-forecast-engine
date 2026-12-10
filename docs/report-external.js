/* External report evidence: explicit allowlisted source, on-demand only, no proxy/cache. */
(function(root){
'use strict';
const analysis=typeof module!=='undefined'&&module.exports?require('./analysis-workspace.js'):root.TitanAnalysis;
const remote=()=>typeof module!=='undefined'&&module.exports?require('./remote-observations.js'):root.TitanRemoteObs;
const MAX=2*1024*1024,H=3600000;
function catalog(kind,upper,now=Date.now()){
 if(kind==='aviation')return [...analysis.aviationSources.filter(p=>['sigwx-medium','sigwx-high','wafc-windtemp'].includes(p.id)).map(p=>({id:p.id,kind:'aviation',title:p.title,source:p.source,provider_url:p.url,note:p.prompt})),{id:'cbloop',kind:'aviation',title:'CB forecast · still frame',source:'BMKG Aviation',note:'Prakiraan CB; bukan deteksi CB. Pilih satu frame, periksa inisialisasi dan waktu berlaku.',manual_only:true}];
 if(kind==='satellite')return remote().products.filter(p=>p.kind==='image'&&!p.dailyCB&&p.media&&p.age).map(p=>({id:p.id,kind:'satellite',title:p.title,source:p.type,path:p.media,provider_url:p.url,age:p.age,zone:p.timeZone||'UTC',note:p.description}));
 if(kind==='atmosphere')return analysis.sources.flatMap(p=>[p.image&&{id:p.id,kind:'atmosphere',title:p.title,source:p.source,path:p.image,provider_url:p.url,note:p.prompt},p.alternate?.image&&{id:p.id+'-alternate',kind:'atmosphere',title:p.alternate.label,source:p.source,path:p.alternate.image,provider_url:p.url,note:p.prompt}].filter(Boolean));
 if(kind!=='upperair'||upper?.schema!=='titan-bmkg-upper-air-v1'||upper.source!=='https://web-aviation.bmkg.go.id/web/upper_air.php'||!Number.isFinite(Date.parse(upper.retrieved_utc))||Date.parse(upper.retrieved_utc)>now||now-Date.parse(upper.retrieved_utc)>24*H)return [];
 const today=new Date(now).toISOString().slice(0,10);
 return Object.entries(upper.groups||{}).filter(([g])=>['rason','parameter','stability','turbulence','icing','wind'].includes(g)).flatMap(([g,data])=>{
  const d=data?.date;if(typeof d!=='string'||!/^\d{8}$/.test(d)||!Array.isArray(data.products))return [];
  const iso=d.slice(4)+'-'+d.slice(2,4)+'-'+d.slice(0,2),ms=Date.parse(iso+'T00:00:00Z');
  if(!Number.isFinite(ms)||new Date(ms).toISOString().slice(0,10)!==iso||iso>today||Date.parse(today)-ms>48*H)return [];
  return [...new Set(data.products.filter(n=>typeof n==='string'&&/^[A-Za-z0-9][A-Za-z0-9_.-]{0,150}\.png$/.test(n)&&!n.includes('..')))].slice(0,600).map(n=>({id:g+':'+d+':'+n,kind:'upperair',title:n.replace(/\.png$/,'').replace(/_/g,' '),source:'BMKG Aviation · Upper Air',path:'https://web-aviation.bmkg.go.id/rason2/'+d+'/'+encodeURIComponent(n),provider_url:upper.source,directory_date:iso,note:'Tanggal direktori bukan waktu pengamatan; bukan pengamatan radiosonde langsung di WAWP.'}));
 });
}
function aviationSelection(item,{date='',hour='',level=''}={}){
 if(item?.kind!=='aviation')return null;
 if(item.id==='cbloop'){
  const t=Date.parse(date+'T00:00:00Z');
  if(!/^\d{4}-\d{2}-\d{2}$/.test(date)||!Number.isFinite(t)||new Date(t).toISOString().slice(0,10)!==date)return null;
  const url=remote().cbAnimationUrl(t);
  return {...item,path:url,provider_url:url,request_date:date,request_zone:'WIB'};
 }
 const p=analysis.aviationSources.find(x=>x.id===item.id);
 if(!p)return null;
 const url=analysis.chartUrl(p,{date,hour,level});
 return url?{...item,path:url,request_date:item.id==='wafc-windtemp'?undefined:date,request_hour:hour,request_level:item.id==='wafc-windtemp'?level:undefined,request_zone:'UTC'}:null;
}
function review(item,{printed='',period='',confirmed=false}={},now=Date.now()){
 if(!item||!confirmed)return null;
 if(item.kind==='satellite'){
  const utc=remote().sourceUtc(printed,item.zone),ms=utc===null?NaN:Date.parse(utc+':00Z');
  if(!Number.isFinite(ms)||ms>now||now-ms>item.age*60000)return null;
  return {printed_source_time:printed,printed_zone:item.zone,source_time_utc:new Date(ms).toISOString(),expires_at_utc:new Date(ms+item.age*60000).toISOString(),time_verification:'forecaster_read_original'};
 }
 if(!['atmosphere','upperair','aviation'].includes(item.kind)||typeof period!=='string'||!period.trim()||period.trim().length>160)return null;
 return {printed_period:period.trim(),time_verification:'forecaster_read_original',freshness:'not_automatically_verified'};
}
function imageType(bytes){
 const b=bytes;if(b.length<12||b.length>MAX)return null;
 if([137,80,78,71,13,10,26,10].every((v,i)=>b[i]===v))return 'image/png';
 if(b[0]===255&&b[1]===216&&b[2]===255)return 'image/jpeg';
 if(String.fromCharCode(...b.slice(0,4))==='RIFF'&&String.fromCharCode(...b.slice(8,12))==='WEBP')return 'image/webp';
 if(['GIF87a','GIF89a'].includes(String.fromCharCode(...b.slice(0,6))))return 'image/gif';
 return null;
}
function isExternal(a){return ['satellite','atmosphere','upperair','aviation'].includes(a?.kind);}
const api={catalog,aviationSelection,review,imageType,isExternal,MAX};
if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.TitanReportExternal=api;
})(typeof globalThis!=='undefined'?globalThis:this);

function setupReportExternal(addAsset,remaining,hasAsset){
 const api=TitanReportExternal,el=id=>document.getElementById(id),panel=el('report-external'),kind=el('report-external-kind'),product=el('report-external-product'),source=el('report-external-source'),status=el('report-external-status'),preview=el('report-external-preview'),file=el('report-external-file'),thumb=el('report-external-thumb'),printed=el('report-external-time'),period=el('report-external-period'),timeLabel=el('report-external-time-label'),confirm=el('report-external-confirm'),caption=el('report-external-caption'),add=el('report-external-add');
 const controls=el('report-external-aviation'),date=el('report-external-date'),hour=el('report-external-hour'),level=el('report-external-level');
 date.value=new Date().toISOString().slice(0,10);hour.value='00';level.value='850';
 let rows=[],candidate=null,request=0,busy=false;
 const base=()=>rows.find(r=>r.id===product.value);
 const item=()=>base()?.kind==='aviation'?api.aviationSelection(base(),{date:date.value,hour:hour.value,level:level.value}):base();
 const metadata=()=>api.review(item(),{printed:printed.value,period:period.value,confirmed:confirm.checked});
 const idFor=a=>a.kind+':'+a.product+':'+a.sha256;
 function sync(){const p=item(),review=metadata();preview.disabled=busy||!p||p.manual_only;file.disabled=busy||!p;add.disabled=busy||!candidate||!review||remaining()<=0||hasAsset(idFor(candidate));}
 function clear(){++request;busy=false;candidate=null;file.value='';thumb.hidden=true;thumb.removeAttribute('src');printed.value='';period.value='';confirm.checked=false;caption.value='';sync();}
 function choose(){clear();const b=base();controls.hidden=b?.kind!=='aviation';el('report-external-date-label').hidden=b?.id==='wafc-windtemp';el('report-external-hour-label').hidden=b?.id==='cbloop';el('report-external-level-label').hidden=b?.id!=='wafc-windtemp';const p=item();source.hidden=!p;if(p)source.href=p.provider_url;timeLabel.hidden=p?.kind!=='satellite';el('report-external-period-label').hidden=!p||p.kind==='satellite';el('report-external-time-text').textContent='Waktu tercetak ('+(p?.zone||'UTC')+')';status.textContent=p?p.note+' · Periksa waktu dan legenda pada gambar.':'Produk belum tersedia.';sync();}
 async function load(){clear();rows=[];product.replaceChildren();product.disabled=true;source.hidden=true;const token=++request;status.textContent='Memuat daftar produk…';try{let upper=null;if(kind.value==='upperair'){const res=await fetch('data/bmkg-upper-air.json',{cache:'no-store',signal:AbortSignal.timeout(8000)});if(!res.ok)throw Error('Katalog tidak tersedia');upper=await res.json();}if(token!==request)return;rows=api.catalog(kind.value,upper);for(const r of rows){const o=document.createElement('option');o.value=r.id;o.textContent=r.title;product.append(o);}product.disabled=!rows.length;choose();}catch(e){if(token===request){status.textContent='Daftar produk tidak tersedia.';sync();}}}
 async function bounded(res){
  if(!res.ok||res.type==='opaque')throw Error('Gambar tidak dapat dibaca');
  const declared=Number(res.headers.get('content-length'));if(declared>api.MAX)throw Error('Gambar melebihi 2 MiB');
  if(!res.body)throw Error('Respons gambar kosong');
  const reader=res.body.getReader();let chunks=[],n=0;
  try{while(true){const {done,value}=await reader.read();if(done)break;n+=value.byteLength;if(n>api.MAX)throw Error('Gambar melebihi 2 MiB');chunks.push(value);}}finally{await reader.cancel().catch(()=>{});}
  const b=new Uint8Array(n);let offset=0;for(const c of chunks){b.set(c,offset);offset+=c.byteLength;}return b;
 }
 const hash=async bytes=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),v=>v.toString(16).padStart(2,'0')).join('');
 async function decode(bytes,p,method){
  let type=api.imageType(bytes);if(!type)throw Error('Format tidak didukung atau gambar melebihi 2 MiB');
  if(type==='image/gif')throw Error('GIF tidak dilampirkan langsung. Simpan satu frame yang telah ditinjau sebagai PNG/JPEG, lalu pilih berkas.');
  const blob=new Blob([bytes],{type});const bitmap=await createImageBitmap(blob);
  try{if(bitmap.width*bitmap.height>20000000)throw Error('Dimensi gambar terlalu besar');}finally{bitmap.close();}
  const sha256=await hash(bytes),image=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=reject;reader.readAsDataURL(blob);});
  return {kind:p.kind,product:p.id,title:p.title,source:p.source,path:p.path,provider_url:p.provider_url,directory_date:p.directory_date,request_date:p.request_date,request_hour:p.request_hour,request_level:p.request_level,request_zone:p.request_zone,description:p.note,bytes:bytes.length,sha256,image,captured_utc:new Date().toISOString(),retrieval:method};
 }
 async function capture(method,local){
  const p=item();if(!p||method==='provider_fetch'&&p.manual_only)return;clear();const token=++request;busy=true;sync();status.textContent='Memeriksa gambar…';
  try{
   let bytes;if(method==='provider_fetch'){const u=new URL(p.path);if(u.protocol!=='https:')throw Error('Sumber tidak diizinkan');const res=await fetch(u,{mode:'cors',credentials:'omit',redirect:'error',cache:'no-store',referrerPolicy:'no-referrer',signal:AbortSignal.timeout(15000)});bytes=await bounded(res);}
   else{if(!local||local.size>api.MAX)throw Error('Pilih gambar hingga 2 MiB');bytes=new Uint8Array(await local.arrayBuffer());}
   const a=await decode(bytes,p,method);if(token!==request)return;candidate=a;thumb.src=a.image;thumb.hidden=false;status.textContent=(method==='provider_fetch'?'Gambar diterima dari URL penyedia.':'Berkas dari prakirawan; sumber asli belum diverifikasi.')+' Periksa waktu/periode tercetak, kemudian konfirmasi.';
  }catch(e){if(token===request)status.textContent='Tidak dapat melampirkan gambar langsung: '+e.message+'. Buka sumber resmi, lalu pilih berkas gambar statis jika diperlukan.';}
  finally{if(token===request){busy=false;sync();}}
 }
 preview.onclick=()=>capture('provider_fetch');file.onchange=()=>{const selected=file.files?.[0];if(selected)capture('forecaster_file',selected);};
 add.onclick=()=>{const verified=metadata();if(!candidate||!verified||remaining()<=0)return;const a={...candidate,...verified,id:idFor(candidate),caption:caption.value.trim().slice(0,300)};if(hasAsset(a.id))return;addAsset(a);sync();};
 for(const input of [printed,period,confirm])input.addEventListener('input',sync);
 kind.onchange=load;product.onchange=choose;for(const c of [date,hour,level])c.onchange=choose;el('report-external-reload').onclick=load;panel.addEventListener('toggle',()=>{if(panel.open&&!rows.length&&!busy)load();});
 sync();return {sync,clear};
}
