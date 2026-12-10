'use strict';
// Isolated browser fixture: synthetic data never published or committed to docs/data.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const selectSection=(p,id)=>p.locator('#mobile-section-select').isVisible().then(mobile=>mobile?p.locator('#mobile-section-select').selectOption(id):p.locator('.nav-links [data-tab="'+id+'"]').click());
const root='http://127.0.0.1:8765';
const mapFixture='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jD3sAAAAASUVORK5CYII=';
const now=Date.now(),hour=Math.floor(now/3600000)*3600000;
const nativeWebp=Buffer.from('UklGRjQAAABXRUJQVlA4ICgAAACQAQCdASoQABAAAUAmJZACdLoAA5gA/vHcj7U2Kqed3+LaR0KjQAAA','base64');
const nativePng=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAIAAACQkWg2AAAAGUlEQVR4nGPUjapgIAUwkaR6VMOohiGlAQA+5AEfJr2QDQAAAABJRU5ErkJggg==','base64');
const panelId='b'.repeat(64),panelHash=require('node:crypto').createHash('sha256').update(nativeWebp).digest('hex');
const iso=t=>new Date(t).toISOString();
const wita=t=>iso(t+8*3600000).slice(0,19).replace('T',' ');
const manifest={contract:'raw-model-preview-v1',status:'model_only',as_of_utc:iso(now-60000),expires_at_utc:iso(now+3600000),models:{ECMWF_HRES:{},GFS_GLOBAL:{}},rows_sha256:'a'.repeat(64),taf_status:'withheld_pending_independent_validation'};
const rows=Array.from({length:30},(_,i)=>({Datetime:wita(hour+i*3600000),Temperature:30-i%3,Dewpoint:24,Wind:5+i%4,Gust:i===3?null:12,Rain:i===2?null:i%4,Pressure:1011,'Wind Dir.':240,'High Clouds':20,'Mid Clouds':40,'Low Clouds':i===4?null:60,Model_Count:2}));
const values=Object.fromEntries(rows.map((r,i)=>[r.Datetime,i===2?null:i%4]));
const individual={Preview_Manifest:manifest,Temperature:{ECMWF_HRES:Object.fromEntries(rows.map(r=>[r.Datetime,r.Temperature]))},Dewpoint:{ECMWF_HRES:Object.fromEntries(rows.map(r=>[r.Datetime,r.Dewpoint]))},'Wind Speed':{ECMWF_HRES:Object.fromEntries(rows.map(r=>[r.Datetime,r.Wind]))},Rainfall:{ECMWF_HRES:values,GFS_GLOBAL:values},Model_Metadata:{}};
const archive={metrics:{Month:{Temperature:{overall:{ECMWF_HRES:{MAE:1,RMSE:1.2,Bias:0.2}}},Rainfall:{overall:{ECMWF_HRES:{HSS:.3,CSI:.4}},significance:{fused:{dm_stat:1,p_value:.01,nw_bandwidth:4}}}}}};
async function fixture(browser,mode,viewport){
  const page=await browser.newPage({viewport,hasTouch:mode==='fresh'});
  const errors=[],requested=[];let documentRequests=0,releaseMembers;const memberGate=new Promise(resolve=>releaseMembers=resolve);
  let awosRequests=0,chartRequests=[];
  const proxy='https://awos-fixture.invalid/awos';
  const aviationProxy='https://wawp-forecast-engine.anzthebest0.workers.dev/bmkg-aviation';
  const group=t=>iso(t).slice(8,13).replace('T','');
  const automaticTaf='TAF WAWP '+group(hour-2*3600000)+'00Z '+group(hour-3600000)+'/'+group(hour+23*3600000)+' 09008KT 9999 SCT020=';
  page.on('pageerror',e=>{errors.push(e.stack||e.message);console.error('PAGE ERROR',mode,e.stack||e.message);});
  page.on('console',m=>{if(m.type()==='error'&&!/Failed to load resource|net::ERR_FAILED/.test(m.text())){console.log('BROWSER CONSOLE',mode,m.text());if(/attribute (?:width|height|transform|d):.*NaN/.test(m.text()))errors.push(m.text());}});
  await page.route('**/*',async route=>{
    const u=new URL(route.request().url());
    if(u.hostname==='cdn.jsdelivr.net'&&u.pathname.includes('apexcharts'))return route.fulfill({path:require.resolve('apexcharts/dist/apexcharts.min.js'),contentType:'application/javascript'});
    if(u.origin===root&&u.pathname==='/data/bmkg-tanggetada.json'){
      const slot=hour+3600000;
      return route.fulfill({json:{schema:'titan-bmkg-tanggetada-v1',source:'https://api.bmkg.go.id/publik/prakiraan-cuaca?adm4=74.01.18.2002',retrieved_at_utc:iso(now),forecast:{lokasi:{adm4:'74.01.18.2002'},data:[{cuaca:[[{utc_datetime:iso(slot).slice(0,19),analysis_date:iso(hour-3600000).slice(0,19),weather_desc:'Berawan',t:29.7,ws:7.4,wd:'NW'}]]}]}}});
    }
    if(u.href==='https://inderaja.bmkg.go.id/IMAGE/HIMA/H08_EH_Indonesia.png')return route.fulfill({contentType:'image/png',body:nativePng,headers:{'Access-Control-Allow-Origin':root}});
    if(u.href===aviationProxy){
      const headers={'Access-Control-Allow-Origin':root};
      if(mode!=='fresh')return route.fulfill({status:503,json:{status:'disabled'},headers});
      const observed=now-now%60000;
      return route.fulfill({json:{schema:'titan-bmkg-aviation-v1',station:'WAWP',checked_at_utc:iso(now),taf:automaticTaf,
        observation:{raw:'METAR WAWP '+group(observed)+iso(observed).slice(14,16)+'Z 09008KT 9999 SCT020 29/25 Q1010=',observed_at_utc:iso(observed)}},headers});
    }
    if(u.href===proxy+'-history?hours=24'){
      const at=Date.now(),stamp=t=>iso(t).slice(0,19)+'Z';
      const samples=[10,5,1].map((m,i)=>({schema:'titan-local-awos-v1',station:'WAWP',source:'AWOSnet',observed_at_utc:stamp(at-m*60000),retrieved_at_utc:stamp(at-m*60000+1000),wind_average_minutes:2,wind_reference:'true',units_confirmed:true,temperature_c:28+i/2,dewpoint_c:24,wind_speed_kt:5+i,gust_kt:10+i}));
      return route.fulfill({json:{schema:'titan-awos-history-v1',station:'WAWP',source:'AWOSnet',retention_hours:24,window_hours:24,wind_reference:'unverified_source_bearing',generated_at_utc:stamp(at),rows:samples,reports:[]},headers:{'Access-Control-Allow-Origin':root}});
    }
    if(u.href===proxy){awosRequests++;return route.fulfill({json:{schema:'titan-local-awos-v1',station:'WAWP',source:'AWOSnet',observed_at_utc:iso(Date.now()-2000).slice(0,19)+'Z',retrieved_at_utc:iso(Date.now()-1000).slice(0,19)+'Z',wind_average_minutes:2,wind_reference:'true',units_confirmed:true,wind_speed_kt:awosRequests===1?7:0,altimeter_setting_hpa:1012.5,rain_current_hour_mm:0,source_epoch_offset_seconds:28900},headers:{'Access-Control-Allow-Origin':root}});}
    if(/\/clim_data\/IDCK000072\/(rnino_3\.4|iod1)\.png$/.test(u.pathname)){
      chartRequests.push(u.href);
      return route.fulfill({contentType:'image/svg+xml',body:'<svg xmlns="http://www.w3.org/2000/svg" width="800" height="500"><rect width="800" height="500" fill="white"/></svg>'});
    }
    if(u.hostname==='ncics.org'||u.hostname==='cews.bmkg.go.id'||/\/model\/highsigwx\//.test(u.pathname)){chartRequests.push(u.href);return route.abort();}
    if(u.origin!==root)return route.abort();
    if(u.pathname==='/titan/catalog.json'){
      const init=iso(hour-3600000),valid=iso(hour+3600000),window=[iso(hour),valid],panel={id:panelId,sha256:panelHash,path:'panels/'+panelId+'.webp',bytes:nativeWebp.length,model:'gfs',product:'rain',domain:'kolaka',init_utc:init,valid_utc:valid,window_utc:window,lead:2,qc:[]};
      return route.fulfill({json:{report:{passed:true,sources:{gfs:{cycle:init}}},labels:{gfs:'Fixture GFS'},products:{rain:{title:'Fixture rainfall',unit:'mm'}},comparisons:[{product:'rain',domain:'kolaka',valid_utc:valid,window_utc:window,panels:[panel]}]}});
    }
    if(u.pathname==='/titan/panels/'+panelId+'.webp')return route.fulfill({contentType:'image/webp',body:nativeWebp});
    if(u.pathname==='/data/wawp-skewt/manifest.json'){
      const valid=iso(hour+3600000),stamp=valid.slice(0,13).replace(/[-T]/g,'');
      return route.fulfill({json:{schema:'titan-wawp-skewt-v1',station:'WAWP',generated_at_utc:iso(now),expires_at_utc:iso(now+3600000),profiles:[{model:'gfs',init_utc:iso(hour-3600000),valid_utc:valid,path:'gfs-'+stamp+'.png',image_bytes:nativePng.length,image_sha256:require('node:crypto').createHash('sha256').update(nativePng).digest('hex'),levels:Array(8).fill({}),grid_lat:-4.25,grid_lon:121.5}]}});
    }
    if(/^\/data\/wawp-skewt\/gfs-\d{10}\.png$/.test(u.pathname))return route.fulfill({contentType:'image/png',body:nativePng});
    if(u.pathname==='/titan/catalog.js'){
      const catalog={labels:{ifs:'Fixture IFS',gfs:'Fixture GFS'},products:{rain:{title:'Fixture rainfall',unit:'mm'}},comparisons:[1,2,3,4].map((h,i)=>({product:'rain',domain:'kolaka',valid_utc:iso(hour+h*3600000),window_utc:[iso(hour+(h-1)*3600000),iso(hour+h*3600000)],panels:[{model:i%2?'gfs':'ifs',init_utc:iso(hour-3600000),path:'fixture-map.png?frame='+i,scale:i%2?'0–50 mm':'0–100 mm',legend:'fixture',extent:[120,123,-5,-2]}]}))};
      return route.fulfill({contentType:'application/javascript',body:'window.TITAN_CATALOG='+JSON.stringify(catalog)});
    }
    if(u.pathname==='/titan/fixture-map.png')return route.fulfill({contentType:'image/png',body:Buffer.from(mapFixture,'base64')});
    if(u.pathname==='/titan/')return route.fulfill({contentType:'text/html',body:'<p id="map-window">06–09 UTC</p><p id="freshness-status">Fixture cycle</p><div id="panels"><article><p class="map-model-meta">Init 00 UTC · H+9</p><button class="map"><img alt="Fixture map · Kolaka" src="fixture-map.png"></button></article></div>'});
    if(u.pathname==='/'){documentRequests++;const body=fs.readFileSync(path.join('docs','index.html'),'utf8').replace(/name="titan-awos-proxy" content="[^"]*"/,'name="titan-awos-proxy" content="'+(mode==='mismatch'?proxy:'')+'"');return route.fulfill({body,contentType:'text/html'});}
    if(!u.pathname.startsWith('/data/'))return route.continue();
    const name=u.pathname.split('/').pop();requested.push(name);
    let data={};
    if(name==='taf_guidance.json')data={metadata:{preview_manifest:mode==='expired'?{...manifest,expires_at_utc:iso(now-1000)}:manifest,latest_data_pull_utc:iso(now-60000)},data:rows};
    else if(name==='individual_models.json'){if(mode==='fresh')await memberGate;data=mode==='mismatch'?{...individual,Preview_Manifest:{...manifest,as_of_utc:iso(now-120000)}}:individual;}
    else if(name==='latest_weights.json')data={weights:{}};
    else if(name==='latest_performance.json')data=archive;
    else if(name==='persistency.json')data=[{Datetime:iso(hour-7200000).slice(0,19).replace('T',' '),temperature:27},{Datetime:iso(hour).slice(0,19).replace('T',' '),temperature:28}];
    else if(name==='tafor_intel.json')data={default:{taf_text:'FIXTURE MUST NEVER DISPLAY'}};
    else return route.fulfill({status:404,body:'Unavailable fixture'});
    return route.fulfill({json:data});
  });
  await page.goto(root+'/?hours=12&tz=UTC#tab-matrix');
  const loc=s=>page.locator(s);
  await page.waitForFunction(()=>!document.getElementById('preview-safety-banner').textContent.includes('until freshness'));
  await page.waitForFunction(()=>!document.getElementById('update-time').textContent.includes('Loading'));
  assert.match(await loc('#taf-text-display').textContent(),/withheld/i);
  assert.equal(await loc('#github-pat-input').count(),0);
  assert(requested.includes('taf_guidance.json')&&requested.includes('individual_models.json'));assert(requested.every(x=>['individual_models.json','taf_guidance.json'].includes(x)),'Initial point rendering must not fetch reference exports');
  if(mode==='fresh'){assert.equal(await loc('#tab-spread').getAttribute('data-point-state'),'pending');assert.equal(await loc('#data-table tbody tr').count(),12,'Point mean must be available while member response is deliberately blocked');releaseMembers();console.log('TITAN_INDEPENDENT_MEAN_PASS');}
  const open=async id=>{
    const parent=({'tab-observations':'tab-intel','tab-spread':'tab-meteogram','tab-matrix':'tab-meteogram','tab-models':'tab-meteogram','tab-regional':'tab-spatial','tab-verify':'tab-climatology','tab-persistency':'tab-climatology','tab-weighter':'tab-health'})[id]||id;
    await selectSection(page,parent);
    if(id==='tab-regional')await loc('#spatial-analysis-link').click();
    else if(id==='tab-observations')await loc('#brief-station-details').click();
    else if(parent!==id)await loc('[data-workspace-view="'+id+'"]').click();
    await loc('#'+id).waitFor({state:'visible'});
  };
  if(mode==='expired'){
    assert.match(await loc('#preview-safety-banner').textContent(),/^EXPIRED —/);
    assert.equal(await loc('#data-table tbody tr').count(),0);
  }else{
    await loc('#data-table tbody tr').first().waitFor();
    assert.equal(await loc('#data-table tbody tr').count(),12);
    assert.match(await loc('#data-table tbody tr').first().textContent(),/UTC/);
    await open('tab-meteogram');
    await loc('#forecast-only-detail > summary').click();
    await loc('#chart-temp .apexcharts-svg').first().waitFor({timeout:15000});
    if(mode==='fresh'){
      await loc('#global-handover').click();
      assert.equal(await loc('#report-capture-spatial').count(),0);
      assert.equal(await loc('#report-capture-point').count(),0);
      assert.equal(await loc('#report-visualization input:checked').count(),0);
      await loc('#shift-preview-report').click();
      await loc('#report-inline-preview').waitFor({state:'visible'});
      const brief=await loc('#report-inline-preview').getAttribute('srcdoc');
      assert(brief.includes('Rentang terlebar pada jam yang sama')&&!brief.includes('<figure'));
      await loc('#report-visualization input[value="rain"]').check();
      await loc('#shift-preview-report').click();
      assert((await loc('#report-inline-preview').getAttribute('srcdoc')).includes('<svg'));
      await loc('#report-library > summary').click();
      const addNative=async()=>{await loc('#report-library-preview').click();await loc('#report-library-add:not([disabled])').waitFor({state:'visible'});await loc('#report-library-add').click();};
      await addNative();
      await loc('#report-library-kind').selectOption('skewt');
      await addNative();
      assert.equal(await loc('#report-chart-count').textContent(),'3/3 dipilih');
      assert(await loc('#report-visualization input[value="wind"]').isDisabled());
      assert(await loc('#report-library-add').isDisabled());
      const reportFrame=page.frameLocator('#report-inline-preview');
      await reportFrame.locator('figure.report-native-evidence img').last().waitFor({state:'visible'});
      assert.equal(await reportFrame.locator('figure.report-native-evidence img').count(),2);
      await page.waitForFunction(()=>document.getElementById('report-inline-preview').srcdoc.includes('data:image/webp;base64,'));
      const embedded=await loc('#report-inline-preview').getAttribute('srcdoc');
      const evidenceManifest=JSON.parse(embedded.match(/<script type="application\/json" id="titan-report-manifest">([\s\S]*?)<\/script>/)[1]);
      assert.equal(evidenceManifest.visual_evidence.length,2);assert.equal(evidenceManifest.visual_evidence[0].sha256,panelHash);assert(!('image' in evidenceManifest.visual_evidence[0]));
      const fileWait=page.waitForEvent('download');await loc('#shift-export').click();const saved=await fileWait;assert.equal(fs.readFileSync(await saved.path(),'utf8'),embedded);
      assert.equal(await loc('#report-mode').inputValue(),'ringkas');
      await loc('#report-mode').selectOption('lengkap');
      assert.equal(await loc('#report-chart-count').textContent(),'3/6 dipilih');
      for(const id of ['wind','dir','temp'])await loc('#report-visualization input[value="'+id+'"]').check();
      assert.equal(await loc('#report-chart-count').textContent(),'6/6 dipilih');
      assert(await loc('#report-visualization input[value="gust"]').isDisabled());
      await loc('#report-mode').selectOption('ringkas');
      assert.equal(await loc('#report-mode').inputValue(),'lengkap');
      assert.equal(await loc('#report-chart-count').textContent(),'6/6 dipilih');
      assert.match(await loc('#shift-report-status').textContent(),/Hapus 3/);
      await loc('#report-mode').selectOption('khusus');
      assert.equal(await loc('#report-chart-count').textContent(),'6/10 dipilih');
      await loc('#report-visualization input[value="gust"]').check();
      assert.equal(await loc('#report-chart-count').textContent(),'7/10 dipilih');
      const special=await loc('#report-inline-preview').getAttribute('srcdoc');
      const specialManifest=JSON.parse(special.match(/<script type="application\/json" id="titan-report-manifest">([\s\S]*?)<\/script>/)[1]);
      assert.equal(specialManifest.report_mode,'khusus');assert.equal(specialManifest.visual_limit,10);
      assert.equal(specialManifest.visualizations.length+specialManifest.visual_evidence.length,7);
      for(const id of ['wind','dir','temp','gust'])await loc('#report-visualization input[value="'+id+'"]').uncheck();
      await loc('#report-library-selected button').first().click();await loc('#report-library-selected button').first().click();
      await loc('#report-mode').selectOption('ringkas');
      assert.equal(await loc('#report-chart-count').textContent(),'1/3 dipilih');
      await loc('#report-external > summary').click();
      await loc('#report-external-kind').selectOption('satellite');
      await loc('#report-external-product').selectOption('ir');
      await loc('#report-external-preview').click();
      await loc('#report-external-thumb').waitFor({state:'visible'});
      assert(await loc('#report-external-add').isDisabled());
      await loc('#report-external-time').fill(iso(Date.now()-10*60000).slice(0,16));
      await loc('#report-external-confirm').check();
      await loc('#report-external-add').click();
      assert.equal(await loc('#report-chart-count').textContent(),'2/3 dipilih');
      const obsFrame=page.frameLocator('#report-inline-preview');
      await obsFrame.locator('main section:nth-of-type(2) figure img').waitFor({state:'visible'});
      await loc('#report-external-kind').selectOption('atmosphere');
      await loc('#report-external-product').selectOption('mjo');
      await loc('#report-external-file').setInputFiles({name:'reviewed.png',mimeType:'image/png',buffer:nativePng});
      await loc('#report-external-thumb').waitFor({state:'visible'});
      await loc('#report-external-period').fill('Fixture: printed MJO period');
      await loc('#report-external-confirm').check();
      await loc('#report-external-add').click();
      assert.equal(await loc('#report-chart-count').textContent(),'3/3 dipilih');
      const externalHtml=await loc('#report-inline-preview').getAttribute('srcdoc');
      const externalManifest=JSON.parse(externalHtml.match(/<script type="application\/json" id="titan-report-manifest">([\s\S]*?)<\/script>/)[1]);
      assert.deepEqual(externalManifest.visual_evidence.map(x=>x.retrieval),['provider_fetch','forecaster_file']);
      assert(await loc('#report-visualization input[value="wind"]').isDisabled());
      await loc('#report-library-selected button').first().click();await loc('#report-library-selected button').first().click();
      assert.equal(await loc('#report-chart-count').textContent(),'1/3 dipilih');
      await loc('#report-external-kind').selectOption('aviation');
      await loc('#report-external-product').selectOption('sigwx-medium');
      await loc('#report-external-date').fill('2026-12-08');
      await loc('#report-external-hour').selectOption('06');
      await loc('#report-external-file').setInputFiles({name:'reviewed-sigwx.png',mimeType:'image/png',buffer:nativePng});
      await loc('#report-external-thumb').waitFor({state:'visible'});
      await loc('#report-external-period').fill('Fixture valid 06 UTC');
      await loc('#report-external-confirm').check();
      await loc('#report-external-add').click();
      assert.equal(await loc('#report-chart-count').textContent(),'2/3 dipilih');
      await page.frameLocator('#report-inline-preview').locator('main section:nth-of-type(4) figure img').waitFor({state:'visible'});
      await loc('#report-library-selected button').first().click();
      await loc('#report-external-product').selectOption('cbloop');
      assert(await loc('#report-external-preview').isDisabled());
      await loc('#report-external > summary').click();
      await loc('#report-visualization details > summary').click();
      await loc('#report-visualization input[value="awos"]').check();
      const oldProxy=await page.evaluate(v=>{const el=document.querySelector('meta[name="titan-awos-proxy"]');const old=el.content;el.content=v;return old;},proxy);
      await loc('#report-refresh-awos').click();
      await page.waitForFunction(()=>document.getElementById('report-awos-status').textContent.includes('3 sampel tervalidasi'));
      await page.frameLocator('#report-inline-preview').locator('main section:nth-of-type(2) .report-meteogram svg').waitFor({state:'visible'});
      await loc('#report-visualization input[value="integrated"]').check();
      assert.equal(await loc('#report-chart-count').textContent(),'3/3 dipilih');
      await page.frameLocator('#report-inline-preview').locator('main section:nth-of-type(3) .report-meteogram svg').waitFor({state:'visible'});
      const mh=await loc('#report-inline-preview').getAttribute('srcdoc');
      const mm=JSON.parse(mh.match(/<script type="application\/json" id="titan-report-manifest">([\s\S]*?)<\/script>/)[1]);
      assert.equal(mm.awos_history.rows.length,3);
      await loc('#report-visualization input[value="integrated"]').uncheck();
      await loc('#report-visualization input[value="awos"]').uncheck();
      await loc('#report-visualization input[value="spread"]').check();
      await loc('#report-visualization input[value="spread"]').uncheck();
      await page.evaluate(v=>{document.querySelector('meta[name="titan-awos-proxy"]').content=v;},oldProxy);
      await loc('#report-visualization details > summary').click();
      await loc('#report-library > summary').click();
      await page.setViewportSize({width:390,height:844});
      assert(await loc('#handover-dialog').evaluate(d=>d.scrollWidth<=d.clientWidth+1),'Report dialog must fit on mobile');
      await page.screenshot({path:'browser-audit/brief-report-mobile.png'});
      await page.setViewportSize(viewport);
      await loc('#handover-close').click();
      await open('tab-intel');
      await page.waitForFunction(()=>document.getElementById('issued-taf-api-status').textContent.includes('TAF received'));
      await loc('#issued-taf-code').waitFor({state:'visible'});
      assert.equal(await loc('#issued-taf-code').textContent(),automaticTaf);
      assert.equal(await loc('#issued-taf-reference-panel details').count(),0);
      assert.equal(await loc('a[href*="stamet-tolitoli.bmkg.go.id"]').count(),0);
      assert.match(await loc('#obs-metar-text').textContent(),/METAR WAWP/);
      assert.match(await loc('#obs-metar-status').textContent(),/BMKG Aviation API/);
      assert.equal(await loc('#forecast-references details').count(),0);
      await loc('#bmkg-tanggetada-table tbody tr').first().waitFor({state:'visible'});
      assert.match(await loc('#bmkg-tanggetada-table tbody td').first().textContent(),/^\d{1,2} [A-Za-z]+,? \d{2}:\d{2}$/);
      assert.deepEqual(await loc('#bmkg-tanggetada-table td').allTextContents().then(cells=>cells.slice(1)), ['Berawan','30 °C','4 kt NW']);
      const comparison=loc('#bmkg-tanggetada-comparison');
      assert.equal(await comparison.isVisible(),false);
      await loc('#bmkg-tanggetada-compare').click();
      assert(await comparison.isVisible());
      assert.deepEqual(await loc('#bmkg-tanggetada-titan td').allTextContents().then(cells=>cells.slice(1)), ['29 °C','6 kt','1 mm']);
      await page.setViewportSize({width:390,height:844});
      assert(await loc('#issued-taf-code').isVisible());
      assert(await loc('#issued-taf-code').evaluate(pre=>pre.scrollWidth<=pre.clientWidth+1),'TAF code must wrap on mobile');
      for(const id of ['#bmkg-tanggetada-table','#bmkg-tanggetada-titan']){
        assert(await loc(id).evaluate(table=>table.scrollWidth<=table.clientWidth),'Forecast table must fit at 390px');
      }
      await comparison.getByRole('button',{name:'Close'}).click();
      assert.equal(await comparison.isVisible(),false);
      assert(await loc('#bmkg-tanggetada-table').isVisible());
      await page.setViewportSize(viewport);
      await loc('#global-handover').click();
      await loc('#shift-models').fill('Compare the expected wind and timing.');
      await loc('#shift-drivers').fill('Moisture advection overlaps low-level convergence near the coast.');
      await loc('#shift-synthesis').fill('Pantau wind gust dan pergerakan sel konvektif.');
      await loc('#shift-preview-report').click();await loc('#report-inline-preview').waitFor({state:'visible'});assert((await loc('#report-inline-preview').getAttribute('srcdoc')).includes('Moisture advection overlaps'));
      const downloading=page.waitForEvent('download');
      await loc('#shift-export').click();
      const report=await downloading;
      const html=fs.readFileSync(await report.path(),'utf8');
      assert.match(html, /<svg viewBox=/);
      assert(!html.includes('data:image/')&&html.includes('review_period')&&html.includes('guidance_summary'));
      assert(html.includes(automaticTaf)&&html.includes('Berawan')&&html.includes('Compare the expected wind and timing.'));
      assert(html.includes('Laporan BMKG Aviation API'));
      assert(html.includes('4 kt NW')&&html.includes('Waktu inisialisasi model belum tercatat'));
      assert(html.indexOf('Diagnosis atmosfer')<html.indexOf('TAF terbaru yang diterima'));
      assert(html.includes('Moisture advection overlaps')&&html.includes('pergerakan sel konvektif'));
      const reportPage=await browser.newPage({viewport});
      await reportPage.setContent(html);
      assert.equal(await reportPage.locator('main pre').filter({hasText:'METAR WAWP'}).count(),1);
      assert.equal(await reportPage.locator('.analysis em[lang="en"]').filter({hasText:/^wind gust$/}).count(),1);
      assert.equal(await reportPage.locator('figure svg').count(),1);assert.equal(await reportPage.locator('figure img').count(),0);
      await reportPage.screenshot({path:'browser-audit/shift-report-'+viewport.width+'.png',fullPage:true});
      await reportPage.close();
      await loc('#handover-close').click();
      await open('tab-meteogram');
    }
    await loc('#advanced-meteogram > summary').click();
    await loc('#chart-ttd .apexcharts-svg').first().waitFor({timeout:15000});
    assert.equal(await loc('#tab-meteogram [data-preview-zone]').textContent(),'UTC');
    assert.match(await loc('#terminal-time option').first().textContent(),/UTC$/);
    assert.equal(await loc('.wind-barb-cell').count(),12);
    await loc('#terminal-next').click();
    await page.waitForFunction(()=>document.querySelector('#unified-readout')?.textContent.includes('Model ·'));
    assert.match(await loc('#unified-readout').textContent(),/UTC/);
    await page.screenshot({path:'browser-audit/'+mode+'-meteogram-'+viewport.width+'.png',fullPage:false});
    await open('tab-spread');
    if(mode==='fresh'){
      await loc('.rain-model-table').waitFor();
      for(const id of ['spread-temp','spread-t-td','spread-wind']) await loc('#'+id+' .apexcharts-svg').first().waitFor({timeout:15000});
      assert.ok(await loc('.rain-model-table .rain-missing').count()>0);
      assert.ok(await loc('.rain-model-table .rain-zero').count()>0);
      const scroll=loc('#spread-rain .preview-scroll');
      const layout=await scroll.evaluate(e=>{const first=e.querySelector('tbody th');e.scrollLeft=0;const initial=first.getBoundingClientRect().left;e.scrollLeft=300;const current=first.getBoundingClientRect().left;return {scroll:e.scrollLeft,delta:Math.abs(current-initial),bg:getComputedStyle(first).backgroundColor,width:first.getBoundingClientRect().width};});
      assert.ok(layout.scroll>0);assert.ok(layout.delta<5);assert.ok(!layout.bg.includes('rgba')&&!layout.bg.includes('transparent'));assert.ok(layout.width>=112);
      await page.screenshot({path:'browser-audit/'+mode+'-rain-scroll-'+viewport.width+'.png'});
    }else{
      await page.waitForFunction(()=>document.querySelector('#tab-spread').dataset.pointState==='unavailable');
      assert.equal(await loc('#tab-spread').getAttribute('data-point-state'),'unavailable');
      assert.match(await loc('#tab-spread .point-empty').textContent(),/Matching individual[- ]model payload unavailable/);
      assert.equal(await loc('#tab-spread .rain-model-table').count(),0);
      assert.equal(await loc('#trace-chart .apexcharts-canvas').count(),0);
      assert.equal(await loc('#data-table tbody tr').count(),12,'Eligible point mean must survive individual-model mismatch');
    }
  }
  await open('tab-regional');
  assert.equal(chartRequests.length,0,'Collapsed charts must not request external images');
  assert.equal(await loc('#tab-regional .analysis-toggle[aria-expanded="true"]').count(),0);
  const scale=async id=>viewport.width<=900?loc('#analysis-scale-select').selectOption(id):loc('#analysis-scales button[data-scale="'+id+'"]').click();
  const product=id=>loc('#analysis-product-select').selectOption(id);
  assert.equal(await loc('#analysis-scale-select option[value="local"]').count(),0);
  await scale('synoptic');
  assert.equal(await loc('#analysis-cards article:not(.diagnostic-card)').count(),1);
  assert.equal(await loc('#analysis-cards article.diagnostic-card').count(),2);
  assert.equal(await loc('#analysis-cards [data-diagnostic="rain"]').count(),0);
  const native=loc('[data-analysis-diagnostic="synoptic-0"]');
  assert.equal(await native.locator('.analysis-native-frame').getAttribute('src'),null);
  await native.locator('.analysis-toggle').click();
  assert.match(await native.locator('.analysis-native-frame').getAttribute('src'),/product=mslp/);
  await native.locator('.analysis-toggle').click();
  assert.equal(await native.locator('.analysis-native-frame').getAttribute('src'),null);
  await scale('meso');assert.equal(await loc('#analysis-cards article:not(.diagnostic-card)').count(),2);assert.equal(await loc('#analysis-cards [data-analysis-source="wawp-skewt"]').count(),1);assert.equal(await loc('#analysis-cards [data-analysis-source="bmkg-upper-air"]').count(),1);assert.equal(await loc('#analysis-cards article.diagnostic-card').count(),2);
  await scale('global');
  const enso=loc('[data-analysis-source="enso"]'),iod=loc('[data-analysis-source="iod"]');
  await product('enso');assert.equal(chartRequests.length,0);await enso.locator('.analysis-toggle').click();await enso.locator('.analysis-chart-media img').waitFor({state:'visible'});
  await product('iod');await iod.locator('.analysis-toggle').click();await iod.locator('.analysis-chart-media img').waitFor({state:'visible'});
  assert.equal(await loc('#analysis-cards .analysis-toggle[aria-expanded="true"]').count(),2);
  assert.equal(chartRequests.length,2);
  await product('enso');await enso.getByRole('button',{name:'Refresh',exact:true}).click();await enso.locator('.analysis-chart-media img').waitFor({state:'visible'});
  assert.equal(chartRequests.length,3);assert.match(chartRequests[2],/_t=/);
  await page.screenshot({path:'browser-audit/'+mode+'-analysis-expanded-'+viewport.width+'.png',fullPage:false});
  await enso.locator('.analysis-toggle').click();assert.equal(await enso.locator('img').count(),0);
  await product('iod');
  assert.equal(await iod.locator('img').isVisible(),true);
  await iod.locator('.analysis-toggle').click();
  const waves=loc('[data-analysis-source="waves"]');await product('waves');await waves.locator('.analysis-toggle').click();
  await page.waitForFunction(()=>document.querySelector('[data-analysis-source="waves"] .analysis-chart-status').textContent.includes('unavailable'));
  assert.equal(await waves.locator('img').count(),0);
  assert.equal(await loc('#aviation-product-sources a[href$="sigwx_medium_level.php"]').count(),1);
  assert.equal(await loc('#aviation-product-sources a[href$="sigwx_high_level.php"]').count(),1);
  await scale('aviation');assert.equal(await loc('#analysis-product-select option').count(),4);assert.equal(await loc('#aviation-product-sources article:visible').count(),1);assert.equal(await loc('#tab-regional .analysis-toggle[aria-expanded="true"]').count(),0);
  assert.equal(await loc('#regional-chart-type').count(),0);
  assert.equal(await loc('#sigwx-image-panel').count(),0);
  await page.screenshot({path:'browser-audit/'+mode+'-analysis-'+viewport.width+'.png',fullPage:false});
  await open('tab-observations');
  assert.equal(await loc('#obs-file,#obs-metar-input,#obs-clear').count(),0);
  if(mode==='mismatch'){
    await page.waitForFunction(()=>document.getElementById('obs-wind_speed_kt').textContent==='7 kt');
    assert.ok(awosRequests>=1);assert.match(await loc('#obs-poll-status').textContent(),/60 s/);
    await loc('#obs-refresh').click();await page.waitForFunction(()=>document.getElementById('obs-wind_speed_kt').textContent==='0 kt');
    assert.equal(await loc('#obs-altimeter_setting_hpa').textContent(),'1012.5 hPa');
    assert.equal(await loc('#obs-rain_current_hour_mm').textContent(),'0 mm');
    assert.match(await loc('#obs-epoch-note').textContent(),/Not used as UTC/);
    await loc('#obs-auto').uncheck();assert.match(await loc('#obs-poll-status').textContent(),/paused/);
  }else {assert.match(await loc('#obs-status').textContent(),/not configured/);assert.equal(await loc('#obs-live-controls').isVisible(),false);}
  await open('tab-intel');
  await page.screenshot({path:'browser-audit/'+mode+'-overview-'+viewport.width+'.png',fullPage:false});
  await open('tab-verify');
  await loc('#legacy-verification summary').click();
  await loc('#historical-scorecard table').waitFor();
  assert.equal(requested.filter(x=>x==='latest_performance.json').length,1);
  assert(requested.includes('workflow-readiness.json'));
  assert.match(await loc('#historical-scorecard').textContent(),/Not exported/);
  assert.equal(await loc('[data-sub="verify-leadtime"]:visible').count(),0);
  assert.equal(await loc('[data-sub="verify-significancy"]:visible').count(),0);
  assert.match(await loc('#legacy-verification').textContent(),/Legacy diurnal, lead-time and significance values remain withheld/);
  for(const id of ['tab-weighter','tab-models','tab-climatology','tab-persistency','tab-health']){await open(id);if(id==='tab-models'&&mode==='fresh')assert.deepEqual(await loc('#model-select option').evaluateAll(els=>els.map(e=>e.value)),['ECMWF_HRES','GFS_GLOBAL']);}
  await open('tab-persistency');
  await page.waitForFunction(()=>document.querySelector('#archive-coverage').textContent.includes('2 distinct archived hourly timestamps'));
  assert.match(await loc('#archive-coverage').textContent(),/1 unrepresented hours/);assert.match(await loc('#persistency-wind-chart').textContent(),/No valid wind speed/);
  assert.equal(requested.filter(x=>x==='persistency.json').length,1);
  await open('tab-verify');assert.equal(requested.filter(x=>x==='latest_performance.json').length,1);
  if(mode==='fresh'){
    await open('tab-spread');
    const plot=loc('#trace-chart'),grid=plot.locator('.apexcharts-grid');
    const guide=plot.locator('.terminal-crosshair'),time=loc('#trace-time');
    await loc('#trace-param').selectOption('Rainfall');
    await guide.waitFor({state:'visible'});
    const pointAt=async index=>{
      await grid.scrollIntoViewIfNeeded();
      return plot.evaluate((mount,i)=>{
        const grid=gridRect(mount),bounds=terminalBounds(terminalState.rows);
        const epoch=previewValidEpoch(terminalState.rows[i].Datetime);
        return {epoch,x:grid.left+grid.width*(epoch-bounds.min)/(bounds.max-bounds.min),
          y:grid.top+grid.height/2,top:grid.top,bottom:grid.bottom};
      },index);
    };
    const selected=async point=>{
      await page.waitForFunction(epoch=>document.getElementById('trace-time').dateTime===new Date(epoch).toISOString(),point.epoch);
      const box=await guide.boundingBox();
      assert(Math.abs(box.x-point.x)<=2&&Math.abs(box.y-point.top)<=2&&Math.abs(box.y+box.height-point.bottom)<=2,
        'Selected hour guide must be aligned to the plotted hour and contained by the plot');
    };
    const desktopPoint=await pointAt(1);
    await page.mouse.move(desktopPoint.x,desktopPoint.y);
    await selected(desktopPoint);
    assert.match(await time.textContent(),/UTC$/);
    assert.deepEqual(await loc('#trace-values strong').allTextContents(),['1.0 mm','1.0 mm']);
    assert.equal(await plot.locator('.apexcharts-tooltip.apexcharts-active').count(),0);
    await plot.press('ArrowRight');
    await selected(await pointAt(2));
    assert.deepEqual(await loc('#trace-values strong').allTextContents(),['—','—']);
    await page.setViewportSize({width:390,height:844});
    await page.waitForFunction(()=>document.querySelector('#trace-chart .apexcharts-svg')?.getBoundingClientRect().width<=390);
    const phonePoint=await pointAt(3);
    await page.touchscreen.tap(phonePoint.x,phonePoint.y);
    await selected(phonePoint);
    assert(await loc('#trace-readout').evaluate(el=>el.scrollWidth<=el.clientWidth+1));
    await page.setViewportSize(viewport);
    const trace=loc('#trace-models input[data-trace-model="ECMWF_HRES"]');
    await trace.waitFor();await trace.uncheck();
    await loc('#preview-zone').selectOption('WITA');
    await page.waitForURL(u=>u.searchParams.get('tz')==='WITA');
    await page.waitForFunction(()=>document.querySelector('#tab-spread')?.dataset.pointState==='available');
    await trace.waitFor();assert.equal(await trace.isChecked(),false);
    assert.equal(await loc('#trace-models input[data-trace-model="GFS_GLOBAL"]').isChecked(),true);
    assert.equal(documentRequests,1,'Display setting change must not reload the document');
    assert.equal(requested.filter(x=>x==='taf_guidance.json').length,1);
    assert.equal(requested.filter(x=>x==='individual_models.json').length,1);
    console.log('TITAN_POPULATED_TRACE_PERSISTENCE_PASS');
  }
  await page.screenshot({path:'browser-audit/'+mode+'-'+viewport.width+'.png',fullPage:false});
  assert.deepEqual(errors,[],'uncaught browser exceptions');
  await page.close();
}
(async()=>{fs.mkdirSync('browser-audit',{recursive:true});const browser=await chromium.launch({headless:true});try{await fixture(browser,'fresh',{width:1440,height:900});await fixture(browser,'expired',{width:390,height:844});await fixture(browser,'mismatch',{width:1280,height:800});console.log('PASS: isolated Chromium dashboard fixture scenarios');}finally{await browser.close();}})().catch(e=>{console.error(e);process.exitCode=1;});


