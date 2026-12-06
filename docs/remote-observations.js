/* Source-review browser UI: all URLs explicitly allowlisted, no ingestion or persistence. */
(function(root){
'use strict';
const BMKG="https://www.bmkg.go.id/cuaca/";
// Date folder convention from the supplied BMKG animation URL.
function cbAnimationUrl(epoch=Date.now()){
 const date=new Date(epoch+7*3600000).toISOString().slice(0,10);
 const [y,m,d]=date.split("-"),key=d+m+y;
 return "https://web-aviation.bmkg.go.id/prakcb/"+key+"/CB_FORECAST_ANIMATION_"+key+".gif";
}
const products=[
 {id:"ir",group:"Primary monitoring",title:"Himawari IR enhanced",type:"Satellite observation · BMKG",kind:"image",url:BMKG+"satelit/himawari-ir-enhanced",media:"https://inderaja.bmkg.go.id/IMAGE/HIMA/H08_EH_Indonesia.png",age:30,description:"Cloud-top temperature. Compare consecutive frames at the provider; cold tops alone do not establish surface rainfall."},
 {id:"radar",group:"Primary monitoring",title:"BMKG radar",type:"Published radar · BMKG",kind:"link",url:BMKG+"radar",description:"Open the official interactive radar, zoom toward Kolaka and check scan timestamp, coverage, beam blockage and the published rainfall legend. No echo does not establish no rain."},
 {id:"lightning-image",group:"Primary monitoring",title:"Lightning + IR · 10 min",type:"Published lightning distribution · BMKG LDN",kind:"image",url:BMKG+"satelit/citra-sebaran-kejadian-petir",media:"https://inderaja.bmkg.go.id/IMAGE/LDN/ld_a10.png",age:30,timeZone:"WIB",description:"National 10-minute detection window over IR imagery. Enter the printed END time in WIB (UTC+7), not WITA. Detection coverage and latency vary; no symbols do not establish no lightning."},
 {id:"lightning",group:"Primary monitoring",title:"Lightning monitoring · BMKG",type:"Lightning observations · BMKG",kind:"link",url:"https://lightning.bmkg.go.id/map/monitoring",description:"Official interactive lightning monitor offers 20, 40 and 60-minute windows and animation, satellite and radar overlays. Open the provider and verify the displayed clock and detection timestamps; live feed availability and regional sensor coverage are not established by page retrieval. Absence of detections is not proof of no thunder."},
 {id:"windy",group:"Convection development · satellite and derived",title:"Interactive satellite · Kolaka",type:"Third-party satellite viewer · Windy",kind:"frame",url:"https://www.windy.com/?satellite,-4.263,121.536,7",media:"https://embed.windy.com/embed.html?type=map&location=coordinates&metricRain=default&metricTemp=default&metricWind=default&zoom=7&overlay=satellite&product=satellite&level=surface&lat=-4.263&lon=121.536&detailLat=-4.263&detailLon=121.536&marker=true",description:"Centered near WAWP. Provider controls animation and observation time. No radar coverage is implied."},
 {id:"rdca",group:"Convection development · satellite and derived",title:"RDCA · Sulawesi region",type:"Satellite-derived convection potential · BMKG / JMA",kind:"image",url:BMKG+"satelit/himawari-rdca/4",media:"https://inderaja.bmkg.go.id/IMAGE/HIMA/H08_RD_Region3.png",age:45,description:"Region 3 includes Sulawesi. Red marks indicate cumulus with potential for CB development in the next hour from the printed source time, not confirmed CB, airport arrival or an official warning."},
 {id:"rain-potential",group:"Convection development · satellite and derived",title:"Rainfall Potential · Sultra",type:"Satellite-derived rainfall potential · BMKG",kind:"image",url:BMKG+"satelit/himawari-rainfall-potential/35",media:"https://inderaja.bmkg.go.id/IMAGE/HIMA/H08_RP_Sultra.png",age:30,description:"Southeast Sulawesi map. Cloud-top-temperature-based potential intensity categories, not gauge measurements, radar reflectivity or verified surface rain."},
 {id:"wv",group:"Supporting satellite diagnostics",title:"Himawari water vapor enhanced",type:"Satellite observation · BMKG",kind:"image",url:BMKG+"satelit/himawari-water-vapor-enhanced",media:"https://inderaja.bmkg.go.id/IMAGE/HIMA/H08_WE_Indonesia.png",age:30,description:"Middle and upper tropospheric moisture imagery, not a direct humidity sounding."},
 {id:"convective-cloud",group:"Supporting satellite diagnostics",title:"Convective Cloud",type:"Satellite-derived cloud coverage · BMKG / JMA",kind:"image",url:BMKG+"satelit/himawari-convective-cloud",media:"https://inderaja.bmkg.go.id/IMAGE/HCAI/CVC/HCAI_CVC_Indonesia.png",age:90,description:"National overview of estimated convective cloud coverage, published hourly. Use alongside higher-detail regional IR and radar; not an airport thunderstorm determination."},
 {id:"cloud-top-height",group:"Supporting satellite diagnostics",title:"Cloud Top Height",type:"Satellite-derived cloud height · BMKG / JMA",kind:"image",url:BMKG+"satelit/himawari-cloud-top-height",media:"https://inderaja.bmkg.go.id/IMAGE/HCAI/HTC/HCAI_HTC_Indonesia.png",age:90,description:"National hourly cloud-top height estimate in km, not an observed cloud base or certified flight-level measurement."},
 {id:"cloud-type",group:"Supporting satellite diagnostics",title:"Cloud Type",type:"Satellite-derived cloud classification · BMKG / JMA",kind:"image",url:BMKG+"satelit/himawari-cloud-type",media:"https://inderaja.bmkg.go.id/IMAGE/HCAI/CLC/HCAI_CLC_Indonesia.png",age:90,description:"National hourly cloud classification, including CB. Interpret with original legend and timestamp; does not establish visibility or airport present weather."},
 {id:"cbloop",group:"Convective forecast · not observations",title:"Daily CB forecast animation · BMKG",type:"Published CB forecast GIF · BMKG Aviation",kind:"image",dailyCB:true,description:"Daily dated forecast animation, not detected CB. Inspect the printed initialization and valid times on the animation. Date selection uses WIB (UTC+7) as a provisional provider calendar convention; no older GIF is silently substituted."}
];
function age(value,now,limit){
 if(!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(value))return {state:"invalid"};
 const ms=Date.parse(value+":00Z");
 if(!Number.isFinite(ms)||new Date(ms).toISOString().slice(0,16)!==value||ms>now)return {state:"invalid"};
 const minutes=Math.floor((now-ms)/60000);
 return {state:now-ms<=limit*60000?"recent":"stale",minutes};
}
// Parse the original printed wall clock; never use browser-local time zone.
function sourceUtc(value,zone="UTC"){
 if(!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(value)||!["UTC","WIB"].includes(zone))return null;
 const ms=Date.parse(value+":00Z");
 if(!Number.isFinite(ms)||new Date(ms).toISOString().slice(0,16)!==value)return null;
 return new Date(ms-(zone==="WIB"?7*3600000:0)).toISOString().slice(0,16);
}
const api={products,age,sourceUtc,cbAnimationUrl};if(typeof module!=="undefined"&&module.exports)module.exports=api;else root.TitanRemoteObs=api;
})(typeof globalThis!=="undefined"?globalThis:this);
function setupRemoteObservations(){
 const el=id=>document.getElementById(id);if(!el("remote-products"))return;
 let current=null,token=0,timeout=null,confirmed=null;
 const status=el("remote-status"),media=el("remote-media"),review=el("remote-time-review"),picker=el("remote-product-select");
 const viewer=el("remote-image-viewer"),viewerMedia=el("remote-viewer-media"),expand=el("remote-expand");
 let viewingImage=null,viewerToken=null;
 function setViewerMode(mode){
  viewerMedia.dataset.mode=mode;
  el("remote-fit").setAttribute("aria-pressed",String(mode==="fit"));
  el("remote-native").setAttribute("aria-pressed",String(mode==="native"));
  viewerMedia.scrollTo(0,0);
 }
 expand.onclick=()=>{
  const img=media.querySelector("img:not([hidden])");
  if(!img||!current||viewer.open)return;
  viewingImage=img;viewerToken=token;el("remote-viewer-title").textContent=current.title;
  viewerMedia.append(img);setViewerMode("fit");viewer.showModal();
 };
 el("remote-fit").onclick=()=>setViewerMode("fit");
 el("remote-native").onclick=()=>setViewerMode("native");
 el("remote-viewer-close").onclick=()=>viewer.close();
 viewer.addEventListener("close",()=>{
  if(viewingImage&&viewerToken===token)media.append(viewingImage);
  viewingImage=null;viewerToken=null;viewerMedia.replaceChildren();
 });
 function renderAge(){if(confirmed===null||!current?.age)return;const utc=TitanRemoteObs.sourceUtc(confirmed,current.timeZone||"UTC"),a=TitanRemoteObs.age(utc,Date.now(),current.age);const converted=current.timeZone==="WIB"&&utc?" ("+utc.replace("T"," ")+" UTC)":"";el("remote-age").textContent=a.state==="invalid"?"Invalid or future printed source time; do not use as current.":a.state==="stale"?"Stale under TITAN review policy ("+a.minutes+" min old). Not current evidence."+converted:"Manually entered time: "+a.minutes+" min old. Timestamp not independently verified."+converted;}
 function select(item){
  if(item.dailyCB){const url=TitanRemoteObs.cbAnimationUrl();item={...item,url,media:url};}
  current=item;const request=++token;clearTimeout(timeout);confirmed=null;
  if(viewer.open)viewer.close();
  viewingImage=null;viewerMedia.replaceChildren();media.replaceChildren();review.hidden=true;review.open=false;expand.hidden=true;
  el("remote-timestamp").value="";el("remote-age").textContent="Unverified — image retrieval time is not observation time.";
  el("remote-time-label").textContent=item.timeZone==="WIB"?"Printed detection-window END time (WIB, UTC+7; enter manually)":"Printed source time (UTC; enter manually after reading chart)";
  el("remote-products").querySelectorAll("button").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.product===item.id)));
  document.querySelectorAll("[data-quick-product]").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.quickProduct===item.id)));
  if(picker)picker.value=item.id;
  el("remote-title").textContent=item.title;el("remote-type").textContent=item.type;el("remote-description").textContent=item.description;
  el("remote-source").href=item.url;el("remote-source").hidden=false;el("remote-source").textContent="Open provider ↗";el("remote-original").hidden=item.kind!=="image";el("remote-reload").hidden=item.kind==="link";
  if(item.kind==="link"){
   status.textContent="Provider link only. Embedded access and live coverage are not established.";
   const note=document.createElement("p");note.className="section-note remote-empty";note.textContent="Open the provider to review the interactive map and its original valid time.";media.append(note);
   if(item.extra){const a=document.createElement("a");a.href=item.extra;a.target="_blank";a.rel="noopener noreferrer";a.textContent="Open supplementary source";media.append(a);}return;
  }
  if(item.kind==="frame"){status.textContent="External interactive viewer requested. Check the provider timestamp; embedding and content availability depend on provider and browser.";const f=document.createElement("iframe");f.title=item.title;f.src=item.media;f.referrerPolicy="strict-origin-when-cross-origin";media.append(f);return;}
  el("remote-original").href=item.media;status.textContent=item.dailyCB?"Requesting dated CB forecast animation · "+item.media.match(/prakcb\/(\d{8})\//)[1]+" (DDMMYYYY). Validity unverified.":"Requesting original provider image. Timestamp unverified.";
  const img=new Image();img.alt=item.title+" — original provider image";img.hidden=true;media.append(img);
  function fail(){if(request!==token)return;clearTimeout(timeout);img.onload=null;img.onerror=null;img.hidden=true;img.removeAttribute("src");status.textContent=item.dailyCB?"Requested daily CB forecast GIF unavailable. Open original source directly; no older forecast substituted.":"Provider image unavailable. Open original source directly; no cached image is shown as current.";review.hidden=true;expand.hidden=true;}
  img.onload=()=>{if(request!==token)return;clearTimeout(timeout);if(!img.naturalWidth){fail();return;}img.hidden=false;expand.hidden=false;status.textContent="Image received "+new Date().toISOString().slice(0,19)+" UTC — printed time UNVERIFIED. "+(item.age?"Check printed observation time.":"Check forecast initialization and validity.");review.hidden=!item.age;};
  img.onerror=fail;timeout=setTimeout(fail,15000);
  const u=new URL(item.media);if(!item.dailyCB)u.searchParams.set("_t",Date.now());img.src=u.href;
 }
 let last="",group;for(const item of TitanRemoteObs.products){
  if(last!==item.group){const h=document.createElement("h4");h.className="remote-group";h.textContent=item.group;el("remote-products").append(h);if(picker){group=document.createElement("optgroup");group.label=item.group;picker.append(group);}last=item.group;}
  const b=document.createElement("button");b.type="button";b.className="remote-product";b.dataset.product=item.id;b.setAttribute("aria-pressed","false");b.textContent=item.title;b.onclick=()=>select(item);el("remote-products").append(b);
  if(group){const option=document.createElement("option");option.value=item.id;option.textContent=item.title;group.append(option);}
 }
 if(picker){picker.options[0].disabled=true;picker.onchange=()=>{const item=TitanRemoteObs.products.find(x=>x.id===picker.value);if(item)select(item);};}
 document.querySelectorAll("[data-quick-product]").forEach(b=>b.onclick=()=>{const item=TitanRemoteObs.products.find(x=>x.id===b.dataset.quickProduct);if(item)select(item);});
 el("remote-reload").onclick=()=>{if(current)select(current)};
 el("remote-time-check").onclick=()=>{confirmed=el("remote-timestamp").value;renderAge();};
 el("remote-timestamp").oninput=()=>{confirmed=null;el("remote-age").textContent="Unverified — check the entered printed time.";};
 setInterval(renderAge,30000);
}


