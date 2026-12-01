'use strict';
// Read-only public-site acceptance sample; no data generation or archive mutation.
const {chromium}=require('playwright'),fs=require('node:fs');
const site='https://anzthebest0-cpu.github.io/wawp-forecast-engine/';
const marker='dashboard.js?v=p4-final-1',n=10;
const archives=new Set(['tafor_intel.json','latest_weights.json','latest_performance.json','climatology.json','db_health.json','persistency.json','diurnal_climatology.json','system_workflow.json','operational_residuals.json','tafor_shadow.json','weight_history.jsonl','workflow-readiness.json']);
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const quantile=(v,q)=>{const s=v.slice().sort((a,b)=>a-b);return s.length?s[Math.max(0,Math.ceil(s.length*q)-1)]:null;};
(async()=>{
 const browser=await chromium.launch({headless:true});const results=[];
 try{
  // Publication is asynchronous on GitHub; never benchmark the previous release as this one.
  let deployed=false;
  for(let i=0;i<72;i++){
   try{const r=await fetch(site+'?audit_release='+Date.now(),{signal:AbortSignal.timeout(8000),cache:'no-store'});deployed=r.ok&&(await r.text()).includes(marker);}catch(_){}
   if(deployed)break;await sleep(10000);
  }
  if(!deployed)throw Error('Expected release marker not yet published; benchmark not run');
  for(let i=0;i<n;i++){
   const context=await browser.newContext({viewport:{width:1366,height:768}});
   const p=await context.newPage();const errors=[];p.on('pageerror',e=>errors.push(e.message));
   let requests=[];
   p.on('request',r=>{try{const u=new URL(r.url());if(u.origin===new URL(site).origin&&u.pathname.includes('/data/'))requests.push(u.pathname.split('/').pop());}catch(_){}});
   for(const mode of ['cold','warm']){
    requests=[];errors.length=0;
    const record={sample:i+1,mode};
    try{
     await p.goto(site,{waitUntil:'domcontentloaded',timeout:25000});
     if(!await p.locator('script[src*="'+marker+'"]').count())throw Error('Release marker changed during benchmark');
     await p.waitForFunction(()=>{const b=document.querySelector('#preview-safety-banner');return b&&!b.textContent.includes('until freshness');},{},{timeout:25000});
     Object.assign(record,await p.evaluate(()=>{
      const b=document.querySelector('#preview-safety-banner').textContent,nav=performance.getEntriesByType('navigation')[0],resources=performance.getEntriesByType('resource');
      const rows=Math.max(0,document.querySelectorAll('#brief-hourly table thead th').length-1);
      return {gate:b,point_hours:rows,point_ready_ms:Math.round(performance.now()),fcp_ms:Math.round(performance.getEntriesByName('first-contentful-paint')[0]?.startTime||0),dcl_ms:Math.round(nav?.domContentLoadedEventEnd||0),decoded_resource_bytes:resources.reduce((a,r)=>a+(r.decodedBodySize||0),0),transferred_resource_bytes:resources.reduce((a,r)=>a+(r.transferSize||0),0)};
     }));
     record.eligible=record.gate.startsWith('RAW MODEL PREVIEW')&&record.point_hours>0;
     record.archive_requests=[...new Set(requests.filter(x=>archives.has(x)))];record.point_requests=[...new Set(requests)];record.page_errors=errors.slice();
    }catch(e){record.error=e.message;}
    results.push(record);console.log('TITAN_BENCHMARK_SAMPLE',JSON.stringify(record));
   }
   await context.close();
  }
 }finally{await browser.close();fs.mkdirSync('artifacts/titan-audit',{recursive:true});fs.writeFileSync('artifacts/titan-audit/benchmark.json',JSON.stringify({site,marker,results},null,2));}
 const summary={};
 for(const mode of ['cold','warm']){
  const subset=results.filter(r=>r.mode===mode&&r.eligible&&!r.error);
  summary[mode]={eligible:subset.length,total:n,median_point_ready_ms:quantile(subset.map(r=>r.point_ready_ms),.5),p90_point_ready_ms:quantile(subset.map(r=>r.point_ready_ms),.9),median_decoded_resource_bytes:quantile(subset.map(r=>r.decoded_resource_bytes),.5),median_transferred_resource_bytes:quantile(subset.map(r=>r.transferred_resource_bytes),.5)};
 }
 summary.archive_request_violations=results.filter(r=>r.archive_requests?.length).length;
 summary.errors=results.filter(r=>r.error||r.page_errors?.length).length;
 console.log('TITAN_BENCHMARK_SUMMARY',JSON.stringify(summary));
 fs.writeFileSync('artifacts/titan-audit/summary.json',JSON.stringify(summary,null,2));
 if(summary.archive_request_violations||summary.errors||summary.cold.eligible!==n||summary.warm.eligible!==n)process.exitCode=1;
})().catch(e=>{console.error(e);process.exitCode=1});
