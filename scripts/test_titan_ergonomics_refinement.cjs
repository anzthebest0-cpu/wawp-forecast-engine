'use strict';
// Synthetic UI fixtures: no real meteorological products or forecast data.
const assert=require('node:assert/strict');
const {chromium}=require('playwright');
const fs=require('node:fs');
const base='http://127.0.0.1:8765';
const H=3600000,bom=/\/clim_data\/IDCK000072\/(rnino_3\.4|iod1)\.png$/;
const svg='<svg xmlns="http://www.w3.org/2000/svg" width="800" height="500"><rect width="800" height="500" fill="#fff"/><text x="40" y="40">SYNTHETIC LAYOUT FIXTURE</text></svg>';
const selectSection=async(p,id)=>{const primary=id==='tab-observations'?'tab-intel':id;if(await p.locator('#mobile-section-select').isVisible())await p.locator('#mobile-section-select').selectOption(primary);else await p.locator('.nav-links [data-tab="'+primary+'"]').click();if(id==='tab-observations')await p.locator('#brief-station-details').click();};
async function fixture(browser,width,height,expiryMs=H){
 const p=await browser.newPage({viewport:{width,height}}),errors=[],requests=[],chartRequests=[],remoteRequests=[],aviationRequests=[];
 p.on('pageerror',e=>errors.push(e.message));
 const now=Date.now(),iso=t=>new Date(t).toISOString(),hour=Math.floor(now/H)*H;
 const m={contract:'raw-model-preview-v1',status:'model_only',as_of_utc:iso(now-60000),expires_at_utc:iso(now+expiryMs),models:{GFS_GLOBAL:{}}};
 let skewExpired=false,upperAirExpired=false;
 const upperDate=new Date(now).toISOString().slice(0,10).split('-').reverse().join('');
 const skewValid=iso(hour+H),skewStamp=skewValid.slice(0,13).replace(/[-T]/g,'');
 const rows=Array.from({length:96},(_,i)=>({Datetime:iso(hour+i*H+8*H).slice(0,19).replace('T',' '),Temperature:27,Dewpoint:24,Wind:5,Gust:8,Rain:i%4,Pressure:1011,'Wind Dir.':90,'Low Clouds':40,'Mid Clouds':30,'High Clouds':20,Model_Count:1}));
 await p.route('**/*',r=>{const u=new URL(r.request().url());
  if(bom.test(u.pathname)){chartRequests.push(u.href);return r.fulfill({contentType:'image/svg+xml',body:svg});}
  if(u.hostname==='web-aviation.bmkg.go.id'&&/\/storage\/photos\/2\/sigwx_\d{12}\.png$/.test(u.pathname)){aviationRequests.push(u.href);return r.fulfill({contentType:'image/svg+xml',body:svg});}
  if(u.pathname==='/IMAGE/HIMA/H08_EH_Indonesia.png'){remoteRequests.push(u.href);return r.fulfill({contentType:'image/svg+xml',body:svg});}
  if(u.hostname==='cdn.jsdelivr.net')return r.fulfill({contentType:'application/javascript',body:'/* Detailed Apex charts are not exercised here. */'});
  if(u.hostname==='web-aviation.bmkg.go.id'&&u.pathname==='/rason2/'+upperDate+'/SWEAT_Surface_cubic.png'){requests.push('bmkg-sweat-image');return r.fulfill({contentType:'image/svg+xml',body:svg});}
  if(u.origin!==base)return r.abort();
  if(u.pathname==='/titan/')return r.fulfill({contentType:'text/html',body:'<p>Synthetic spatial mount</p>'});
  if(!u.pathname.startsWith('/data/'))return r.continue();
  requests.push(u.pathname);
  if(u.pathname==='/data/bmkg-upper-air.json')return r.fulfill({json:{schema:'titan-bmkg-upper-air-v1',source:'https://web-aviation.bmkg.go.id/web/upper_air.php',retrieved_utc:iso(upperAirExpired?now-25*H:now-60000),groups:{stability:{date:upperDate,products:['SWEAT_Surface_cubic.png']}}}});
  if(u.pathname==='/data/wawp-skewt/manifest.json')return r.fulfill({json:{schema:'titan-wawp-skewt-v1',station:'WAWP',generated_at_utc:iso(now-60000),expires_at_utc:iso(skewExpired?now-1:now+H),profiles:['gfs','ifs-025'].map(model=>({model,init_utc:iso(now-6*H),valid_utc:skewValid,grid_lat:-4.25,grid_lon:121.5,path:model+'-'+skewStamp+'.png',levels:Array(8).fill({})}))}});
  if(/^\/data\/wawp-skewt\/(gfs|ifs-025)-\d{10}\.png$/.test(u.pathname))return r.fulfill({contentType:'image/svg+xml',body:svg});
  if(u.pathname.endsWith('/taf_guidance.json'))return r.fulfill({json:{metadata:{preview_manifest:m,latest_data_pull_utc:iso(now-5*H)},data:rows}});
  return r.fulfill({status:404,body:'Unavailable fixture'});
 });
 await p.goto(base+'/?hours=96&tz=WITA',{waitUntil:'domcontentloaded'});
 await p.waitForFunction(()=>document.getElementById('pull-status').textContent==='Current');
 assert.match(await p.locator('#preview-safety-banner').textContent(),/^CURRENT POINT PREVIEW/);
 assert.match(await p.locator('#point-expiry').textContent(),/^Expires /);
 assert.equal(await p.locator('#mobile-section-select').isVisible(),width<=900);
 // The inline BMKG reference is intentionally eager; historical exports remain lazy.
 assert(requests.every(x=>['/data/taf_guidance.json','/data/individual_models.json','/data/bmkg-tanggetada.json'].includes(x)),'Historical reference exports must remain lazy');
 assert(requests.filter(x=>x==='/data/bmkg-tanggetada.json').length<=1,'Do not duplicate the inline BMKG snapshot request');
 if(expiryMs!==H){
   await selectSection(p,'tab-meteogram');
   await p.waitForFunction(()=>document.getElementById('pull-status').textContent==='Expired',{},{timeout:15000});
   assert.match(await p.locator('#preview-safety-banner').textContent(),/^EXPIRED/);
   assert.equal(await p.locator('#tab-meteogram').getAttribute('data-point-state'),'unavailable');
   assert.equal(await p.locator('#data-table tbody tr').count(),0);
   assert(await p.locator('.unified-meteogram-panel').isVisible());
   assert.equal(await p.locator('#awos-history-meteogram').count(),1);
   assert.equal(await p.evaluate(()=>location.hash),'#tab-meteogram');
   assert.deepEqual(errors,[]);await p.close();return;
 }
 await selectSection(p,'tab-observations');
 assert(await p.locator('#obs-status').isVisible());assert(!(await p.locator('#remote-title').isVisible()));
 assert.equal(await p.locator('#tab-observations #remote-media').count(),0);
 await p.locator('#tab-observations [data-open-tab="tab-nowcast"]').click();
 assert.equal(await p.evaluate(()=>location.hash),'#tab-nowcast');assert(!(await p.locator('#obs-status').isVisible()));
 assert(await p.locator('#remote-title').isVisible());assert.equal(remoteRequests.length,0);
 assert.equal(await p.locator('#remote-product-select').isVisible(),width<=900);
 assert(await p.evaluate(()=>document.querySelector('.content').scrollTop<=1&&scrollY<=1));
 if(width<=900)await p.locator('#remote-product-select').selectOption('ir');else await p.locator('[data-product="ir"]').click();
 await p.locator('#remote-media img').waitFor({state:'visible'});assert.equal(remoteRequests.length,1);
 assert.equal(await p.locator('#remote-product-select').inputValue(),'ir');assert.match(await p.locator('#remote-status').textContent(),/printed time UNVERIFIED/);
 assert.equal(await p.locator('#remote-media img').evaluate(img=>getComputedStyle(img).objectFit),'contain');
 assert.equal(await p.locator('#tab-nowcast .remote-guidance').evaluate(x=>x.open),false);
 assert.equal(await p.locator('#remote-time-review').evaluate(x=>x.open),false);
 if(width<=900){assert(await p.locator('[data-quick-product="ir"]').isVisible());assert.equal(await p.locator('[data-quick-product="ir"]').getAttribute('aria-pressed'),'true');}
 const fit=await p.evaluate(()=>{const box=id=>{const r=document.querySelector(id).getBoundingClientRect();return {top:r.top,bottom:r.bottom,height:r.height}};return {media:box('#remote-media'),image:box('#remote-media img'),rail:box('.remote-rail'),stage:box('.remote-stage'),content:document.querySelector('.content').scrollTop};});
 assert(fit.image.height<=fit.media.height+1&&fit.media.height>=100,JSON.stringify(fit));
 if(height>=700)assert(fit.image.top>=0&&fit.image.bottom<=height+1&&fit.rail.bottom<=height+1&&fit.content<=1,JSON.stringify(fit));
 assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 await p.screenshot({animations:'disabled',path:'titan-review-screenshots/nowcast-workspace-'+width+'.png'});
 await p.locator('#tab-nowcast [data-open-tab="tab-observations"]').click();assert(await p.locator('#obs-status').isVisible());
 await selectSection(p,'tab-intel');await selectSection(p,'tab-nowcast');
 if(width<=900)await p.locator('#remote-product-select').selectOption('ir');else await p.locator('[data-product="ir"]').click();
 await p.locator('#remote-media img').waitFor({state:'visible'});assert.equal(await p.evaluate(()=>location.hash),'#tab-nowcast');assert.equal(remoteRequests.length,2);
 if(width<=900){
  const image=await p.locator('#remote-media img').boundingBox(),status=await p.locator('#remote-status').boundingBox(),quick=await p.locator('.remote-quick').boundingBox();
  if(height>=640)assert(image.y<height&&status.y>=0&&status.y+status.height<height&&quick.y>=0&&quick.y+quick.height<height,JSON.stringify({image,status,quick}));
  await p.screenshot({animations:'disabled',path:'titan-review-screenshots/nowcast-direct-'+width+'.png'});
 }
 await p.locator('#remote-expand').click();
 assert(await p.locator('#remote-image-viewer').isVisible());assert.equal(await p.locator('#remote-viewer-media img').evaluate(img=>getComputedStyle(img).objectFit),'contain');
 await p.locator('#remote-native').click();assert.equal(await p.locator('#remote-viewer-media').getAttribute('data-mode'),'native');
 await p.locator('#remote-viewer-close').click();await p.locator('#remote-media img').waitFor({state:'visible'});
 assert.equal(remoteRequests.length,2,'Opening/closing the viewer must reuse the image');
 await selectSection(p,'tab-meteogram');
 await p.locator('#awos-history-meteogram svg').first().waitFor();
 const read=await p.locator('#awos-history-meteogram svg').first().evaluate(s=>({label:s.getAttribute('aria-label'),ticks:[...s.querySelectorAll('.axis-date')].map(e=>e.textContent),hours:[...s.querySelectorAll('.obs-context-label')].map(e=>e.textContent).filter(x=>/^\d\d:\d\d$/.test(x))}));
 assert.match(read.label,/WITA time axis/);assert(read.ticks.length>=2);assert(read.hours.every(x=>x.endsWith(':00')));assert(read.hours.length<=8);
 await p.locator('[data-workspace-view="tab-matrix"]').click();
 await p.evaluate(()=>{document.querySelector('.content').scrollTop=1000;window.scrollTo(0,1000);});
 await selectSection(p,'tab-spatial');
 const actions=await p.locator('.spatial-actions').evaluate(el=>{const [a,b]=el.children;const ar=a.getBoundingClientRect(),br=b.getBoundingClientRect();return{gap:br.left-ar.right,delta:Math.abs(ar.height-br.height),top:Math.abs(ar.top-br.top),right:br.right};});
 assert(actions.gap>=0&&actions.gap<=12&&actions.delta<=1&&actions.top<=1&&actions.right<=width+1,JSON.stringify(actions));
 await p.locator('#spatial-analysis-link').click();
 assert.equal(chartRequests.length,0);
 const scroll=await p.evaluate(()=>({content:document.querySelector('.content').scrollTop,window:scrollY}));assert(scroll.content<=1&&scroll.window<=1,JSON.stringify(scroll));
 const enso=p.locator('[data-analysis-source="enso"]'),iod=p.locator('[data-analysis-source="iod"]');
 const product=id=>p.locator('#analysis-product-select').selectOption(id);
 assert.equal(await p.locator('#analysis-cards article:visible').count(),1);
 assert.equal(await p.locator('#analysis-scale-select option[value="local"]').count(),0);
 if(width<=900){assert.equal(await p.locator('#aero-report').isVisible(),false);await p.locator('#analysis-station-toggle').click();assert(await p.locator('#aero-report').isVisible());await p.locator('#analysis-station-toggle').click();assert.equal(await p.locator('#aero-report').isVisible(),false);}
 await product('enso');assert.equal(chartRequests.length,0);await enso.locator('.analysis-toggle').click();await enso.locator('img').waitFor({state:'visible'});
 await product('iod');await iod.locator('.analysis-toggle').click();await iod.locator('img').waitFor({state:'visible'});
 assert.equal(await p.locator('.analysis-comparison-grid article').count(),2);assert.equal(chartRequests.length,2);
 const geom=await p.locator('.analysis-comparison-grid article').evaluateAll(xs=>xs.map(e=>{const r=e.getBoundingClientRect();return {x:r.x,y:r.y,w:r.width};}));
 if(width===1366){assert(Math.abs(geom[0].y-geom[1].y)<2&&geom[0].w>=460&&geom[1].x>geom[0].x,JSON.stringify(geom));}
 if(width<=900){assert.equal(await p.locator('.analysis-comparison-grid article:visible').count(),1);assert(await iod.locator('img').isVisible());assert(!(await enso.locator('img').isVisible()));}
 assert.match(await enso.locator('.analysis-chart-status').textContent(),/not chart validity/);
 if(height>=640){
  try{await p.waitForFunction(()=>{const box=document.querySelector('[data-analysis-source="iod"] img').getBoundingClientRect(),content=document.querySelector('.content'),card=document.querySelector('[data-analysis-source="iod"]');return box.top>=0&&box.bottom<=innerHeight+2&&box.height>=90&&content.scrollTop<=1&&content.scrollHeight-content.clientHeight<=2&&card.scrollHeight-card.clientHeight<=2;},{},{timeout:5000});}
  catch(e){console.error('ANALYSIS_VIEWPORT',await p.evaluate(()=>({image:document.querySelector('[data-analysis-source="iod"] img').getBoundingClientRect().toJSON(),content:document.querySelector('.content').getBoundingClientRect().toJSON(),scroll:document.querySelector('.content').scrollTop,scrollH:document.querySelector('.content').scrollHeight,controls:document.querySelector('.analysis-desk-controls').getBoundingClientRect().toJSON()})));await p.screenshot({path:'titan-review-screenshots/analysis-fit-failure-'+width+'.png'});throw e;}
 }
 assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 await p.screenshot({animations:'disabled',path:'titan-review-screenshots/refinement-comparison-'+width+'.png'});
 await iod.getByRole('button',{name:'Expand diagnostic image'}).click();await p.locator('#analysis-image-viewer').waitFor({state:'visible'});
 assert.equal(await p.locator('#analysis-viewer-media img').count(),1);assert.equal(chartRequests.length,2);
 const expanded=await p.locator('#analysis-viewer-media img').boundingBox();assert(expanded&&expanded.height>0&&expanded.y+expanded.height<=height+1);
 await p.locator('#analysis-viewer-close').click();await iod.locator('img').waitFor({state:'visible'});assert.equal(chartRequests.length,2);
 await product('mjo');await p.locator('[data-analysis-source="mjo"] .analysis-toggle').click();assert.match(await p.locator('#analysis-open-status').textContent(),/Two charts are already open/);assert.equal(chartRequests.length,2);
 await product('enso');assert(await enso.locator('img').isVisible());assert.equal(chartRequests.length,2,'Selecting an already open chart must reuse its image');
 await enso.locator('.analysis-toggle').click();assert.equal(await enso.locator('img').count(),0);assert.equal(await p.locator('.analysis-comparison-grid article').count(),1);
 await product('iod');
 await iod.locator('.analysis-toggle').click();assert.equal(await p.locator('.analysis-comparison').count(),0);
 if(width===390||width===1366){
   assert.equal(requests.filter(x=>x.includes('/wawp-skewt/')).length,0,'Skew-T must be lazy');
   if(width<=900)await p.locator('#analysis-scale-select').selectOption('meso');else await p.locator('#analysis-scales [data-scale="meso"]').click();
   await product('wawp-skewt');
   const profile=p.locator('[data-analysis-source="wawp-skewt"]');
   await profile.locator('.analysis-toggle').click();
   await profile.locator('img').waitFor({state:'visible'});
   assert.match(await profile.locator('.analysis-chart-status').textContent(),/model, not observation/);
   await profile.getByRole('combobox',{name:'Skew-T model'}).selectOption('ifs-025');
   await profile.locator('img[alt*="IFS"]').waitFor({state:'visible'});
   await profile.getByRole('button',{name:'Expand',exact:true}).click();
   await p.locator('#analysis-image-viewer').waitFor({state:'visible'});
   await p.locator('#analysis-viewer-close').click();
   skewExpired=true;await profile.getByRole('button',{name:'Reload cache'}).click();
   await p.waitForFunction(()=>document.querySelector('[data-analysis-source="wawp-skewt"] .analysis-chart-status').textContent.includes('No current validated'));
   assert.equal(await profile.locator('img').count(),0);
   await profile.locator('.analysis-toggle').click();
   assert(!requests.includes('/data/bmkg-upper-air.json'),'Upper air catalog must be lazy');
   await product('bmkg-upper-air');
   const upper=p.locator('[data-analysis-source="bmkg-upper-air"]');
   await upper.locator('.analysis-toggle').click();
   await upper.locator('img').waitFor({state:'visible'});
   assert(requests.includes('bmkg-sweat-image'));
   assert.match(await upper.locator('.analysis-chart-status').textContent(),/verify printed observation time/);
   upperAirExpired=true;await upper.getByRole('button',{name:'Reload catalog'}).click();
   await p.waitForFunction(()=>document.querySelector('[data-analysis-source="bmkg-upper-air"] .analysis-chart-status').textContent.includes('No current catalog'));
   assert.equal(await upper.locator('img').count(),0);
   await upper.locator('.analysis-toggle').click();
 }
 if(width<=900)await p.locator('#analysis-scale-select').selectOption('aviation');else await p.locator('#analysis-scales [data-scale="aviation"]').click();
 assert.equal(await p.locator('#analysis-product-select option').count(),4);assert.equal(await p.locator('#aviation-chart-cards article:visible').count(),1);
 assert.equal(chartRequests.length,2);assert.equal(await p.locator('#analysis-cards').isVisible(),false);
 assert.equal(aviationRequests.length,0);const sigwx=p.locator('[data-analysis-source="sigwx-medium"]');await sigwx.locator('.analysis-toggle').click();await sigwx.locator('img').waitFor({state:'visible'});assert.equal(aviationRequests.length,1);
 await p.screenshot({animations:'disabled',path:'titan-review-screenshots/analysis-aviation-'+width+'.png'});
 if(height>=640){const box=await sigwx.locator('img').boundingBox();assert(box&&box.height>=125&&box.y+box.height<=height+2,JSON.stringify(box));assert(await sigwx.evaluate(e=>e.scrollWidth<=e.clientWidth+2&&e.scrollHeight<=e.clientHeight+2));}
 assert.deepEqual(errors,[]);await p.close();
 console.log('TITAN_ERGONOMICS_FIXTURE_PASS',width,height,JSON.stringify(geom));
}
async function climateFixture(browser,width,height){
 const p=await browser.newPage({viewport:{width,height}}),errors=[];let archiveRequests=0;
 p.on('pageerror',err=>errors.push(err.message));
 const hours=Array.from({length:24},(_,i)=>i),vals=hours.map(i=>i%7+1),stats=Object.fromEntries(hours.map(i=>[i,{mean:25+i%4}]));
 const rain={frequency_pct:vals,intensity_mmh:vals.map(x=>x/2)},gust={frequency_pct:vals,intensity_kt:vals.map(x=>x+15)};
 const climate={metadata:{total_observations:1234,data_period:{start:'2021-01-01',end:'2022-12-31'}},climatology:Object.fromEntries(['temperature','dewpoint','humidity','wind_speed'].map(k=>[k,{stats}])),rain_diurnal_cycle:rain,gust_diurnal_cycle:gust,fog_low_cloud_proxy:{hourly:hours.map(i=>({mean_score:i/24,high_risk_frequency_pct:i}))},seasonal_profiles:{wet:{n:600,hourly:{rain,gust}},dry:{n:634,hourly:{rain,gust}}},operational_briefing:{convective_window_label:'13–16 WITA',bullets:['Synthetic archive briefing']},sea_breeze_regime:{daytime_mean_dir:120,nighttime_mean_dir:280},extreme_event_summary:{percentiles:{temperature_c:{p95:32},wind_gust_kt:{p95:22},rain_wet_hour_mm:{p95:12}},events:{rain_ge_10mm_pct:1,gust_event_pct:2},dominant_wind:{sector:'E',frequency_pct:20}},wind_rose:{sectors:['N','E','S','W'],all:Array.from({length:4},()=>({freq_pct:25,mean_speed_kt:5,gust_event_pct:2}))},monthly_hourly_matrices:{rain_1h:{matrix:Array.from({length:12},()=>vals.map((x,i)=>i===2?null:x/10))}}};
 await p.route('**/*',r=>{const u=new URL(r.request().url());
  if(u.hostname==='cdn.jsdelivr.net'&&u.pathname.includes('apexcharts'))return r.fulfill({path:require.resolve('apexcharts/dist/apexcharts.min.js'),contentType:'application/javascript'});
  if(u.origin!==base)return r.abort();
  if(u.pathname.endsWith('/diurnal_climatology.json')){archiveRequests++;return r.fulfill({json:climate});}
  if(u.pathname.startsWith('/data/'))return r.fulfill({status:404,body:'Unavailable fixture'});
  return r.continue();
 });
 await p.goto(base+'/#tab-climatology');
 const chartIds={seasonal:'clim-season-rain',temperature:'clim-temp-rh-chart',rain:'clim-rain-chart',wind:'clim-wind-chart',fog:'clim-fog-chart',heatmap:'clim-rain-heatmap'};
 const open=async view=>{
  if(width<=900)await p.locator('#clim-view-select').selectOption(view);else await p.locator('[data-clim-target="'+view+'"]').click();
  assert.equal(await p.locator('[data-clim-view]:visible').count(),1);
  assert(await p.locator('[data-clim-view="'+view+'"]').isVisible());
  assert.equal(await p.locator('#clim-view-select').inputValue(),view);
  assert.equal(await p.locator('[data-clim-target="'+view+'"]').getAttribute('aria-pressed'),'true');
  if(chartIds[view])await p.locator('#'+chartIds[view]+' .apexcharts-svg').first().waitFor({state:'visible'});
  assert.equal(await p.locator('#tab-climatology .apexcharts-canvas').count(),chartIds[view]?1:0,'Only the chosen chart should be mounted');
  assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 };
 await p.locator('#clim-season-rain .apexcharts-svg').first().waitFor();
 await p.locator('#clim-season-select').selectOption('dry');
 await p.waitForFunction(()=>document.getElementById('clim-season-summary').textContent.includes('634'));
 await open('overview');assert.equal(await p.locator('#clim-total-obs').textContent(),'1,234');
 await p.locator('.clim-briefing summary').click();assert.match(await p.locator('#climatology-text').textContent(),/Synthetic archive briefing/);
 await open('extremes');assert.match(await p.locator('#clim-p95-gust').textContent(),/22.0 kt/);
 for(const view of ['temperature','rain','wind','fog','direction','heatmap'])await open(view);
 assert((await p.locator('#clim-rain-heatmap .apexcharts-heatmap-rect').count())>=276);
 await p.screenshot({path:'titan-review-screenshots/climatology-heatmap-'+width+'.png'});
 await open('seasonal');assert.equal(await p.locator('#clim-season-select').inputValue(),'dry');
 await open('rain');await p.screenshot({path:'titan-review-screenshots/climatology-chart-'+width+'.png'});
 await selectSection(p,'tab-observations');assert.equal(await p.locator('#tab-climatology .apexcharts-canvas').count(),0);
 await selectSection(p,'tab-climatology');await p.locator('#clim-rain-chart .apexcharts-svg').first().waitFor();
 assert.equal(archiveRequests,1);assert.deepEqual(errors,[]);await p.close();console.log('TITAN_CLIMATOLOGY_WORKSPACE_PASS',width,height);
}
(async()=>{fs.mkdirSync('titan-review-screenshots',{recursive:true});const b=await chromium.launch({headless:true,...(process.env.TITAN_CHROMIUM_PATH?{executablePath:process.env.TITAN_CHROMIUM_PATH}:{})});try{for(const [w,h] of [[360,640],[390,844],[1366,768],[844,390]])await fixture(b,w,h);for(const [w,h] of [[360,640],[390,844],[1366,768]])await climateFixture(b,w,h);await fixture(b,1366,768,5000);console.log('TITAN_EXPIRY_WITHOUT_RELOAD_PASS');}finally{await b.close();}})().catch(e=>{console.error(e);process.exitCode=1;});


