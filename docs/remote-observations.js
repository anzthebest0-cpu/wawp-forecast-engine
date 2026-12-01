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
 {id:"ir",group:"Satellite observations",title:"Himawari IR enhanced",type:"Satellite observation · BMKG",kind:"image",url:BMKG+"satelit/himawari-ir-enhanced",media:"https://inderaja.bmkg.go.id/IMAGE/HIMA/H08_EH_Indonesia.png",age:30,description:"Cloud-top temperature. Compare consecutive frames at the provider; cold tops alone do not establish surface rainfall."},
 {id:"wv",group:"Satellite observations",title:"Himawari water vapor enhanced",type:"Satellite observation · BMKG",kind:"image",url:BMKG+"satelit/himawari-water-vapor-enhanced",media:"https://inderaja.bmkg.go.id/IMAGE/HIMA/H08_WE_Indonesia.png",age:30,description:"Middle and upper tropospheric moisture imagery, not a direct humidity sounding."},
 {id:"windy",group:"Satellite observations",title:"Interactive satellite · Kolaka",type:"Third-party satellite viewer · Windy",kind:"frame",url:"https://www.windy.com/?satellite,-4.263,121.536,7",media:"https://embed.windy.com/embed.html?type=map&location=coordinates&metricRain=default&metricTemp=default&metricWind=default&zoom=7&overlay=satellite&product=satellite&level=surface&lat=-4.263&lon=121.536&detailLat=-4.263&detailLon=121.536&marker=true",description:"Centered near WAWP. Provider controls animation and observation time. No radar coverage is implied."},
 {id:"radar",group:"Radar and lightning",title:"BMKG radar",type:"Published radar · BMKG",kind:"link",url:BMKG+"radar",description:"Open the official interactive radar, zoom toward Kolaka and check scan timestamp, coverage, beam blockage and the published rainfall legend. No echo does not establish no rain."},
 {id:"lightning",group:"Radar and lightning",title:"Lightning monitoring · BMKG",type:"Lightning observations · BMKG",kind:"link",url:"https://lightning.bmkg.go.id/map/monitoring",description:"Official interactive lightning monitor offers 20, 40 and 60-minute windows and animation, satellite and radar overlays. Open the provider and verify the displayed clock and detection timestamps; live feed availability and regional sensor coverage are not established by page retrieval. Absence of detections is not proof of no thunder."},
 {id:"cbloop",group:"Convective forecast · not observations",title:"Daily CB forecast animation · BMKG",type:"Published CB forecast GIF · BMKG Aviation",kind:"image",dailyCB:true,description:"Daily dated forecast animation, not detected CB. Inspect the printed initialization and valid times on the animation. Date selection uses WIB (UTC+7) as a provisional provider calendar convention; no older GIF is silently substituted."}
];
function age(value,now,limit){
 if(!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(value))return {state:"invalid"};
 const ms=Date.parse(value+":00Z");
 if(!Number.isFinite(ms)||new Date(ms).toISOString().slice(0,16)!==value||ms>now)return {state:"invalid"};
 const minutes=Math.floor((now-ms)/60000);
 return {state:now-ms<=limit*60000?"recent":"stale",minutes};
}
const api={products,age,cbAnimationUrl};if(typeof module!=="undefined"&&module.exports)module.exports=api;else root.TitanRemoteObs=api;
})(typeof globalThis!=="undefined"?globalThis:this);
function setupRemoteObservations(){
 const el=id=>document.getElementById(id);if(!el("remote-products"))return;
 let current=null,token=0,timeout=null,confirmed=null;
 const status=el("remote-status"),media=el("remote-media"),review=el("remote-time-review");
 function renderAge(){if(confirmed===null||!current?.age)return;const a=TitanRemoteObs.age(confirmed,Date.now(),current.age);el("remote-age").textContent=a.state==="invalid"?"Invalid or future UTC observation time; do not use as current.":a.state==="stale"?"Stale under TITAN review policy ("+a.minutes+" min old). Not current evidence.":"Manually entered time: "+a.minutes+" min old. Timestamp not independently verified.";}
 function select(item){
  if(item.dailyCB){const url=TitanRemoteObs.cbAnimationUrl();item={...item,url,media:url};}
  current=item;const request=++token;clearTimeout(timeout);confirmed=null;media.replaceChildren();review.hidden=true;el("remote-timestamp").value="";el("remote-age").textContent="Unverified — image retrieval time is not observation time.";
  el("remote-products").querySelectorAll("button").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.product===item.id)));
  el("remote-title").textContent=item.title;el("remote-type").textContent=item.type;el("remote-description").textContent=item.description;
  el("remote-source").href=item.url;el("remote-source").textContent="Open provider";el("remote-original").hidden=item.kind!=="image";el("remote-reload").hidden=item.kind==="link";
  if(item.kind==="link"){status.textContent="Provider link only. Embedded access and live coverage are not established.";if(item.extra){const a=document.createElement("a");a.href=item.extra;a.target="_blank";a.rel="noopener noreferrer";a.textContent="Open supplementary source";media.append(a);}return;}
  if(item.kind==="frame"){status.textContent="External interactive viewer requested. Check the provider timestamp; embedding and content availability depend on provider and browser.";const f=document.createElement("iframe");f.title=item.title;f.src=item.media;f.referrerPolicy="strict-origin-when-cross-origin";media.append(f);return;}
  el("remote-original").href=item.media;status.textContent=item.dailyCB?"Requesting dated CB forecast animation · "+item.media.match(/prakcb\/(\d{8})\//)[1]+" (DDMMYYYY). Validity unverified.":"Requesting original provider image. Timestamp unverified.";
  const img=new Image();img.alt=item.title+" — original provider image";img.hidden=true;media.append(img);
  function fail(){if(request!==token)return;clearTimeout(timeout);img.onload=null;img.onerror=null;img.hidden=true;img.removeAttribute("src");status.textContent=item.dailyCB?"Requested daily CB forecast GIF unavailable. Open original source directly; no older forecast substituted.":"Provider image unavailable. Open original source directly; no cached image is shown as current.";review.hidden=true;}
  img.onload=()=>{if(request!==token)return;clearTimeout(timeout);if(!img.naturalWidth){fail();return;}img.hidden=false;status.textContent="Image received "+new Date().toISOString().slice(0,19)+" UTC — printed time UNVERIFIED. "+(item.age?"Read the observation timestamp before use.":"Read forecast initialization and valid date before use.");review.hidden=!item.age;};
  img.onerror=fail;timeout=setTimeout(fail,15000);
  const u=new URL(item.media);if(!item.dailyCB)u.searchParams.set("_t",Date.now());img.src=u.href;
 }
 let last="";for(const item of TitanRemoteObs.products){if(last!==item.group){const h=document.createElement("h4");h.className="remote-group";h.textContent=item.group;el("remote-products").append(h);last=item.group;}const b=document.createElement("button");b.type="button";b.className="remote-product";b.dataset.product=item.id;b.setAttribute("aria-pressed","false");b.textContent=item.title;b.onclick=()=>{select(item);if(matchMedia("(max-width:900px)").matches)el("remote-title").scrollIntoView({block:"start"});};el("remote-products").append(b);}
 el("remote-reload").onclick=()=>{if(current)select(current)};
 el("remote-time-check").onclick=()=>{confirmed=el("remote-timestamp").value;renderAge();};
 el("remote-timestamp").oninput=()=>{confirmed=null;el("remote-age").textContent="Unverified — check the entered printed time.";};
 setInterval(renderAge,30000);
}
