/* Immutable native and reviewed external evidence; no persistent image cache. */
(function(root){
'use strict';
const H=3600000, MAX=2*1024*1024, hex=/^[0-9a-f]{64}$/;
const evidence=typeof module!=='undefined'&&module.exports?require('./report-evidence.js'):root.TitanReportEvidence;
const labels={'gfs':'GFS 0.25°','ifs-025':'IFS 0.25°','ifs-010':'IFS 0.10°'};
const ts=x=>typeof x==='string'?Date.parse(x):NaN;
const recent=(v,now,h)=>Number.isFinite(ts(v))&&ts(v)<=now&&now-ts(v)<=h*H;
const wita=x=>new Date(ts(x)+8*H).toISOString().slice(0,16).replace('T',' ')+' WITA';
const sizeOk=x=>Number.isInteger(x)&&x>0&&x<=MAX;
function spatial(c,now){
 if(c?.report?.passed!==true||!Array.isArray(c.comparisons)||!c.report.sources||!Object.values(c.report.sources).length||!Object.values(c.report.sources).every(s=>recent(s.cycle,now,24)))return [];
 return c.comparisons.flatMap(g=>Array.isArray(g.panels)&&c.products?.[g.product]&&['regional','sulawesi','kolaka'].includes(g.domain)?g.panels.flatMap(p=>{
  if(!hex.test(p.id)||!hex.test(p.sha256)||p.path!=='panels/'+p.id+'.webp'||!sizeOk(p.bytes)||!c.labels?.[p.model]||p.product!==g.product||p.domain!==g.domain||p.valid_utc!==g.valid_utc||JSON.stringify(p.window_utc)!==JSON.stringify(g.window_utc)||p.init_utc!==c.report.sources[p.model]?.cycle||!recent(p.init_utc,now,24)||!Number.isFinite(p.lead)||ts(p.init_utc)+p.lead*H!==ts(p.valid_utc)||!Array.isArray(p.window_utc)||p.window_utc.length!==2||!p.window_utc.every(t=>Number.isFinite(ts(t))))return [];
  return [{id:'spatial:'+p.id,kind:'spatial',product:g.product,title:c.products[g.product].title,unit:c.products[g.product].unit,domain:g.domain,model:c.labels[p.model],model_id:p.model,init_utc:p.init_utc,valid_utc:p.valid_utc,window_utc:p.window_utc,source:'TITAN · panduan model spasial (riset)',path:'titan/'+p.path,bytes:p.bytes,sha256:p.sha256,expires_at_utc:new Date(Math.min(...Object.values(c.report.sources).map(s=>ts(s.cycle)+24*H))).toISOString(),qc:p.qc??[]}];
 }):[]);
}
function skewt(c,now){
 if(c?.schema!=='titan-wawp-skewt-v1'||c.station!=='WAWP'||!recent(c.generated_at_utc,now,12)||!Number.isFinite(ts(c.expires_at_utc))||ts(c.expires_at_utc)<=now||ts(c.expires_at_utc)-ts(c.generated_at_utc)>12*H||!Array.isArray(c.profiles))return [];
 return c.profiles.flatMap(p=>{
  if(!labels[p.model]||!new RegExp('^'+p.model+'-\\d{10}\\.png$').test(p.path)||!sizeOk(p.image_bytes)||!hex.test(p.image_sha256)||!recent(p.init_utc,ts(c.generated_at_utc),24)||ts(p.valid_utc)<Math.max(now-3*H,ts(p.init_utc))||!Number.isFinite(ts(p.valid_utc))||!Array.isArray(p.levels)||p.levels.length<8||!Number.isFinite(p.grid_lat)||!Number.isFinite(p.grid_lon))return [];
  return [{id:'skewt:'+p.path+':'+p.init_utc,kind:'skewt',product:'skewt',title:'Skew-T WAWP',domain:'WAWP',model:labels[p.model],model_id:p.model,init_utc:p.init_utc,valid_utc:p.valid_utc,source:'TITAN · profil model, bukan radiosonde',path:'data/wawp-skewt/'+p.path,bytes:p.image_bytes,sha256:p.image_sha256,expires_at_utc:new Date(Math.min(ts(c.expires_at_utc),ts(p.valid_utc)+3*H)).toISOString(),grid_lat:p.grid_lat,grid_lon:p.grid_lon}];
 });
}
function current(a,now=Date.now()){return a&&ts(a.expires_at_utc)>now;}
function snapshotMetadata(a){const {image,...meta}=a;return meta;}
function selectedAssets(assets,pointCount=0,mode){return [...new Map((Array.isArray(assets)?assets:[]).filter(a=>a&&['spatial','skewt','atmosphere','upperair','satellite','aviation'].includes(a.kind)&&hex.test(a.sha256)&&sizeOk(a.bytes)&&typeof a.image==='string'&&a.image.length<=Math.ceil(MAX/3)*4+64&&/^data:image\/(?:png|webp|jpeg);base64,[A-Za-z0-9+/]+={0,2}$/.test(a.image)).map(a=>[a.id,a])).values()].slice(0,Math.max(0,evidence.visualLimit(mode)-pointCount));}
const api={spatial,skewt,current,snapshotMetadata,selectedAssets,MAX};
if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.TitanReportLibrary=api;
})(typeof globalThis!=='undefined'?globalThis:this);

function setupReportLibrary(onChange,remaining){
 const lib=TitanReportLibrary,el=id=>document.getElementById(id),panel=el('report-library'),kind=el('report-library-kind'),product=el('report-library-product'),domain=el('report-library-domain'),valid=el('report-library-time'),model=el('report-library-model'),status=el('report-library-status'),caption=el('report-library-caption'),thumb=el('report-library-thumb'),preview=el('report-library-preview'),add=el('report-library-add'),list=el('report-library-selected');
 let catalog=[],assets=[],candidate=null,request=0,busy=false,external=null;
 const fmt=t=>new Date(Date.parse(t)+8*3600000).toISOString().slice(0,16).replace('T',' ')+' WITA';
 function options(select,values){const before=select.value;select.replaceChildren();for(const [value,label] of values){const o=document.createElement('option');o.value=value;o.textContent=label;select.append(o);}if(values.some(([v])=>v===before))select.value=before;select.disabled=!values.length;}
 const unique=(rows,key,label=key)=>[...new Map(rows.map(r=>[r[key],r[label]])).entries()];
 function sync(){const item=choice();preview.disabled=busy||!item||!lib.current(item);add.disabled=busy||!candidate||!lib.current(candidate)||remaining()<=0||assets.some(a=>a.id===candidate.id);external?.sync();}
 function clearCandidate(){++request;busy=false;candidate=null;caption.value='';thumb.hidden=true;thumb.removeAttribute('src');sync();}
 const timeKey=a=>JSON.stringify([a.valid_utc,a.window_utc??null]);
 const timeLabel=a=>fmt(a.valid_utc)+(a.window_utc&&a.window_utc[0]!==a.window_utc[1]?' · '+fmt(a.window_utc[0])+' – '+fmt(a.window_utc[1]):'');
 function choice(){return catalog.find(a=>a.product===product.value&&a.domain===domain.value&&timeKey(a)===valid.value&&a.model_id===model.value);}
 function filters(stage=0){clearCandidate();if(stage<=0)options(product,unique(catalog,'product','title'));let r=catalog.filter(a=>a.product===product.value);if(stage<=1)options(domain,unique(r,'domain'));r=r.filter(a=>a.domain===domain.value);if(stage<=2)options(valid,[...new Map(r.slice().sort((a,b)=>Date.parse(a.valid_utc)-Date.parse(b.valid_utc)).map(a=>[timeKey(a),timeLabel(a)])).entries()]);r=r.filter(a=>timeKey(a)===valid.value);options(model,unique(r,'model_id','model'));sync();status.textContent=choice()?'Pilih model dan waktu, lalu muat gambar.':'Tidak ada produk yang masih berlaku.';}
 async function load(){clearCandidate();catalog=[];filters();const id=++request;status.textContent='Memuat katalog…';try{const res=await fetch(kind.value==='spatial'?'titan/catalog.json':'data/wawp-skewt/manifest.json',{cache:'no-store',signal:AbortSignal.timeout(12000)});if(!res.ok)throw Error('Katalog tidak tersedia');const c=await res.json();if(id!==request)return;catalog=lib[kind.value](c,Date.now());filters();}catch(e){if(id===request){status.textContent='Katalog belum tersedia atau sudah kedaluwarsa.';sync();}}}
 function renderList(){list.replaceChildren();for(const a of assets){const row=document.createElement('div'),t=document.createElement('span'),b=document.createElement('button');row.className='report-library-item';t.textContent=a.title+' · '+(a.model?a.model+' · '+fmt(a.valid_utc):a.source+' · '+(a.printed_period||a.source_time_utc&&fmt(a.source_time_utc)||''));b.type='button';b.textContent='Hapus';b.onclick=()=>{assets=assets.filter(x=>x.id!==a.id);renderList();onChange();};row.append(t,b);list.append(row);}sync();}
 async function readImage(item){
  const url=new URL(item.path,location.href);if(url.origin!==location.origin)throw Error('Sumber tidak diizinkan');
  const res=await fetch(url,{cache:'no-store',signal:AbortSignal.timeout(15000)});if(!res.ok)throw Error('Gambar tidak tersedia');
  const buf=await res.arrayBuffer();if(buf.byteLength!==item.bytes||buf.byteLength>lib.MAX)throw Error('Ukuran gambar berbeda');
  const b=new Uint8Array(buf),png=b[0]===137&&b[1]===80&&b[2]===78&&b[3]===71&&b[4]===13&&b[5]===10&&b[6]===26&&b[7]===10,webp=String.fromCharCode(...b.slice(0,4))==='RIFF'&&String.fromCharCode(...b.slice(8,12))==='WEBP';
  if(item.kind==='spatial'?!webp:!png)throw Error('Format gambar berbeda');
  const sha256=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',buf)),v=>v.toString(16).padStart(2,'0')).join('');
  if(item.sha256&&item.sha256!==sha256)throw Error('Hash gambar berbeda');
  const blob=new Blob([buf],{type:png?'image/png':'image/webp'});
  const bitmap=await createImageBitmap(blob);bitmap.close();
  const image=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=reject;reader.readAsDataURL(blob);});
  return {...item,sha256,image,captured_utc:new Date().toISOString()};
 }
 preview.onclick=async()=>{const item=choice();if(!lib.current(item))return;clearCandidate();const token=++request;busy=true;sync();status.textContent='Memeriksa gambar asli…';try{const a=await readImage(item);if(token!==request)return;if(!lib.current(a))throw Error('Produk kedaluwarsa');candidate=a;thumb.src=a.image;thumb.hidden=false;status.textContent=a.model+' · '+fmt(a.valid_utc)+' · '+Math.ceil(a.bytes/1024)+' KiB · sumber model, bukan pengamatan.';}catch(e){if(token===request)status.textContent='Gambar tidak dapat dilampirkan: '+e.message;}finally{if(token===request){busy=false;sync();}}};
 add.onclick=()=>{if(!candidate||!lib.current(candidate)||remaining()<=0||assets.some(a=>a.id===candidate.id))return;assets=[...assets,{...candidate,caption:caption.value.trim().slice(0,300)}];renderList();onChange();};
 panel.addEventListener('toggle',()=>{if(panel.open&&!catalog.length&&!busy)load();});kind.onchange=load;product.onchange=()=>filters(1);domain.onchange=()=>filters(2);valid.onchange=()=>filters(3);model.onchange=()=>{clearCandidate();status.textContent='Muat gambar untuk model yang dipilih.';};
 el('report-library-reload').onclick=load;
 external=setupReportExternal(a=>{if(remaining()<=0||assets.some(x=>x.id===a.id))return;assets=[...assets,a];renderList();onChange();},remaining,id=>assets.some(a=>a.id===id));renderList();
 return {assets:()=>assets.slice(),sync,clear(){assets=[];clearCandidate();external.clear();renderList();}};
}
