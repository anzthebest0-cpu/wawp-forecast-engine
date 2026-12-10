const assert=require('node:assert/strict');
const {chromium}=require('playwright');
const {epoch,windowRows,numeric}=require('../docs/preview-ui.js');
const base='http://127.0.0.1:8765';
(async()=>{const browser=await chromium.launch();try{
 const page=await browser.newPage({viewport:{width:1366,height:768}});
 await page.route('**/*',async r=>{const u=new URL(r.request().url());if(u.origin===base)return r.continue();if(u.href==='https://cdn.jsdelivr.net/npm/apexcharts@3.54.1/dist/apexcharts.min.js')return r.fulfill({path:require.resolve('apexcharts/dist/apexcharts.min.js'),contentType:'application/javascript'});return r.abort();});
 const guidance=await (await page.request.get(base+'/data/taf_guidance.json')).json();
 const models=await (await page.request.get(base+'/data/individual_models.json')).json();
 const m=guidance.metadata?.preview_manifest;
 const now=Date.now(),eligible=m?.contract==='raw-model-preview-v1'&&m.status==='model_only'&&Date.parse(m.as_of_utc)<=now&&now<Date.parse(m.expires_at_utc);
 const rows=eligible?windowRows(guidance.data||[],now,24):[];
 await page.goto(base+'/?hours=24',{waitUntil:'domcontentloaded'});await page.waitForFunction(()=>document.querySelector('#tab-meteogram')?.dataset.pointState!=='pending');
 await page.locator('[data-tab="tab-meteogram"]').click();
 if(rows.length){
  assert.equal(await page.locator('#tab-meteogram').getAttribute('data-point-state'),'available');
  await page.waitForFunction(()=>document.querySelector('#terminal-timeline .terminal-table tbody tr td'));
  const cells=await page.locator('#terminal-timeline .terminal-table tbody tr').first().locator('td').allTextContents();assert.equal(cells.length,rows.length);
  for(let i=0;i<rows.length;i++){const v=numeric(rows[i].Wind);assert(cells[i].startsWith(v===null?'—':v.toFixed(1)),'Wind value differs from gated payload');}
  await page.waitForFunction(()=>document.querySelectorAll('#awos-history-meteogram .unified-track').length===10);assert(await page.locator('#awos-history-meteogram .unified-track').first().isVisible());assert(!(await page.locator('#forecast-only-detail').getAttribute('open')));await page.locator('#forecast-only-detail > summary').click();
  if(rows.some(r=>numeric(r.Wind)!==null)){
   await page.waitForSelector('#chart-wind .apexcharts-canvas',{state:'visible',timeout:25000});assert(await page.locator('#chart-wind .apexcharts-series path').count()>0,'Wind chart missing actual series');
   assert.equal(await page.locator('#report-capture-point').count(),0,'Legacy attachment control must not return');
   await page.locator('#global-handover').click();
   assert.equal(await page.locator('#report-visualization input:checked').count(),0);
   const local=t=>new Date(t+8*3600000).toISOString().slice(0,16);
   const start=epoch(rows[0].Datetime),end=epoch(rows.at(-1).Datetime);
   await page.locator('#report-period-start').fill(local(Math.floor(start/60000)*60000));
   await page.locator('#report-period-end').fill(local(Math.ceil(end/60000)*60000+60000));
   await page.locator('#shift-preview-report').click();
   const brief=await page.locator('#report-inline-preview').getAttribute('srcdoc');
   assert(brief&&!brief.includes('data:image/'),'Brief report must not embed legacy image bytes');
   // Validate the actual guidance table, not a localized column heading.
   const reportTable=await page.evaluate(html=>{
    const doc=new DOMParser().parseFromString(html,'text/html');
    const table=doc.querySelector('main > section:nth-of-type(3) > table');
    return {headers:table?.tHead?.rows[0]?.cells.length||0,rows:Array.from(table?.tBodies[0]?.rows||[],r=>Array.from(r.cells,c=>c.textContent.trim())),figures:doc.querySelectorAll('figure,svg').length};
   },brief);
   assert.equal(reportTable.headers,4,'Guidance table must retain its four columns');
   assert.equal(reportTable.figures,0,'Brief report must not include a chart');
   const extract=html=>JSON.parse(html.match(/<script type="application\/json" id="titan-report-manifest">([\s\S]*?)<\/script>/)[1]);
   const snapshot=extract(brief),g=snapshot.guidance_summary;
   assert(g&&g.rows_sha256===m.rows_sha256,'Report must reference the gated guidance payload');
   assert.equal(g.slots,rows.length);
   assert.equal(reportTable.rows.length,g.points.length,'Guidance table must include every summarized parameter');
   for(let i=0;i<g.points.length;i++){
    const cells=reportTable.rows[i],p=g.points[i];
    assert.equal(cells.length,4);
    assert(cells[0].endsWith('('+p.unit+')'),'Guidance parameter unit must match the manifest');
    assert.equal(cells[3],p.matched_hours+'/'+g.slots,'Matched-model coverage must match the manifest');
   }
   const wind=g.points.find(p=>p.id==='wind');
   const matched=JSON.stringify(models.Preview_Manifest)===JSON.stringify(m);
   for(let i=0;i<rows.length;i++){
    const row=rows[i],s=wind.series[i],expected=matched?Object.keys(m.models).flatMap(k=>{const v=numeric(models['Wind Speed']?.[k]?.[row.Datetime]);return v===null?[]:[v];}):[];
    assert.equal(Date.parse(s.valid_utc),epoch(row.Datetime));
    assert.equal(s.guidance,numeric(row.Wind));
    assert.equal(s.count,expected.length);
    assert.equal(s.min,expected.length>=2?Math.min(...expected):null);
    assert.equal(s.max,expected.length>=2?Math.max(...expected):null);
   }
   const preview=page.frameLocator('#report-inline-preview');
   async function chooseChart(id,checked,expected){
    await page.locator('#report-visualization input[value="'+id+'"]').setChecked(checked);
    const frameHandle=await page.locator('#report-inline-preview').elementHandle();
    const loadedFrame=await frameHandle.contentFrame();
    assert(loadedFrame,'Report iframe must have a browsing context');
    await loadedFrame.waitForFunction(expected=>{
      const node=document.getElementById('titan-report-manifest');
      return node&&JSON.stringify(JSON.parse(node.textContent).visualizations)===JSON.stringify(expected);
    },expected);
    await preview.locator('h1').waitFor({state:'visible'});
    assert.equal(await page.locator('#shift-export-manifest').isEnabled(),true);
   }
   await chooseChart('gust',true,['gust']);
   await chooseChart('gust',false,[]);
   assert.equal(await preview.locator('figure').count(),0);
   await chooseChart('wind',true,['wind']);
   await chooseChart('dir',true,['wind','dir']);
   await chooseChart('gust',true,['wind','dir','gust']);
   assert(await page.locator('#report-visualization input[value="rain"]').isDisabled());
   assert.equal(await preview.locator('figure,.chart-unavailable').count(),3);
   await page.locator('#handover-close').click();
   await page.locator('#global-handover').click();
   await preview.locator('figure svg').first().waitFor({state:'visible'});
   assert.equal(await preview.locator('figure,.chart-unavailable').count(),3);
   const visual=await page.locator('#report-inline-preview').getAttribute('srcdoc');
   assert(visual.includes('<svg')&&!visual.includes('data:image/'));
   const download=page.waitForEvent('download');await page.locator('#shift-export').click();
   const report=await download;const html=require('node:fs').readFileSync(await report.path(),'utf8');
   assert.equal(html,visual,'Export must match the frozen preview');
   assert.equal(extract(html).visualization,'wind');
   assert.deepEqual(extract(html).visualizations,['wind','dir','gust']);
   const printPage=await browser.newPage();await printPage.setContent(html);
   await printPage.locator('main section').first().evaluate(section=>{const p=document.createElement('p');p.className='analysis';p.textContent=('Catatan pengujian panjang untuk pemenggalan halaman. '.repeat(350));section.append(p);});
   const pdf=await printPage.pdf({preferCSSPageSize:true,printBackground:true});
   assert((pdf.toString('latin1').match(/\/Type\s*\/Page\b/g)||[]).length>1,'Long report must paginate');
   await printPage.close();
   assert(html.includes(m.rows_sha256));
   // Optional real native product smoke test. Never call an external provider.
   await chooseChart('gust',false,['wind','dir']);
   const nativeLib=require('../docs/report-library.js');
   const available=[];
   for(const [kind,url] of [['spatial','/titan/catalog.json'],['skewt','/data/wawp-skewt/manifest.json']]){
    const response=await page.request.get(base+url);
    if(response.ok()){
     const items=nativeLib[kind](await response.json(),Date.now());
     if(items.length)available.push({kind,item:items[0]});
    }
   }
   if(available.length){
    await page.locator('#report-library > summary').click();
    const load=page.locator('#report-library-preview');
    for(const {kind} of available){
     await page.locator('#report-library-kind').selectOption(kind);
     await load.click();
     await page.locator('#report-library-add').click();
     await preview.locator('figure.report-native-evidence img').waitFor({state:'visible'});
     const nativeHtml=await page.locator('#report-inline-preview').getAttribute('srcdoc'),metadata=extract(nativeHtml).visual_evidence[0];
     assert.equal(metadata.kind,kind);assert.match(metadata.sha256,/^[0-9a-f]{64}$/);assert(!('image' in metadata));assert(nativeHtml.includes('data:image/'));
     assert.equal(await page.locator('#report-chart-count').textContent(),'3/3 dipilih');
     const nativePage=await browser.newPage();await nativePage.setContent(nativeHtml);await nativePage.waitForFunction(()=>[...document.images].every(i=>i.complete&&i.naturalWidth>0));const printed=await nativePage.pdf({preferCSSPageSize:true,printBackground:true});assert(printed.length>1000);await nativePage.close();
     await page.locator('#report-library-selected button').click();
     console.log('TITAN_NATIVE_EVIDENCE_PASS',kind,metadata.sha256);
    }
   }else console.log('TITAN_NATIVE_EVIDENCE_UNAVAILABLE (no current validated native images)');
   await page.locator('#handover-close').click();
  }
  if(rows.some(r=>numeric(r.Rain)!==null)){await page.waitForSelector('#chart-rain .apexcharts-canvas',{state:'visible',timeout:25000});assert(await page.locator('#chart-rain .apexcharts-series').count()>0);}
  if(rows.length>1){const selector=page.locator('#terminal-time');await selector.selectOption('0');assert.equal(await selector.inputValue(),'0');await page.locator('#terminal-next').click();assert.equal(await selector.inputValue(),'1');await page.waitForFunction(t=>[...document.querySelectorAll('#chart-wind .terminal-crosshair,#chart-rain .terminal-crosshair,#chart-temp .terminal-crosshair')].filter(x=>!x.hidden&&x.dataset.epoch===String(t)).length>=2,epoch(rows[1].Datetime));assert((await page.locator('#terminal-readout').textContent()).includes('Wind'));await page.locator('#terminal-prev').click();assert.equal(await selector.inputValue(),'0');await page.waitForFunction(t=>[...document.querySelectorAll('#chart-wind .terminal-crosshair,#chart-rain .terminal-crosshair,#chart-temp .terminal-crosshair')].filter(x=>!x.hidden&&x.dataset.epoch===String(t)).length>=2,epoch(rows[0].Datetime));}
  await page.screenshot({path:'titan-review-screenshots/airport-meteogram-1366.png',animations:'disabled',fullPage:true});
  await page.locator('#advanced-meteogram summary').click();await page.waitForFunction(()=>document.querySelector('#chart-pressure')?.dataset.rendered==='1');
  await page.locator('[data-workspace-view="tab-matrix"]').click();assert.equal(await page.locator('#data-table tbody tr').count(),rows.length);
  if(JSON.stringify(models.Preview_Manifest)===JSON.stringify(m)&&Object.keys(models['Wind Speed']||{}).length){
   await page.locator('[data-workspace-view="tab-models"]').click();assert(await page.locator('#model-select option').count()>0);assert(await page.locator('#model-table tbody tr').count()>0);
   await page.locator('[data-workspace-view="tab-spread"]').click();await page.waitForFunction(()=>document.querySelector('#spread-wind .apexcharts-canvas')||document.getElementById('spread-wind')?.textContent.includes('No matched model values'));
   if(Object.keys(models.Rainfall||{}).length)assert(await page.locator('#spread-rain .rain-model-table tbody tr').count()>0);
   await page.waitForSelector('#trace-chart .apexcharts-canvas',{state:'visible'});assert(await page.locator('#trace-models input').count()>0);await page.locator('#trace-param').selectOption('Rainfall');await page.waitForSelector('#trace-chart .apexcharts-canvas',{state:'visible'});
   await page.waitForFunction(()=>{const p=document.querySelector('.model-trace-panel');return p&&Number(getComputedStyle(p).opacity)===1&&p.querySelector('.apexcharts-series path')&&p.getBoundingClientRect().height>0;});
   await page.locator('.model-trace-panel').screenshot({path:'titan-review-screenshots/model-disagreement-1366.png',animations:'disabled'});
   const first=page.locator('#trace-models input').first(),modelId=await first.getAttribute('data-trace-model');await first.uncheck();
   await page.locator('#preview-zone').selectOption('UTC');await page.waitForURL(u=>u.searchParams.get('tz')==='UTC');await page.waitForFunction(()=>document.querySelector('#tab-meteogram')?.dataset.pointState!=='pending');
   // A manifest can legitimately expire during this test; never restore ineligible data.
   if(Date.now()<Date.parse(m.expires_at_utc)){await page.locator('[data-tab="tab-meteogram"]').click();await page.locator('[data-workspace-view="tab-spread"]').click();const saved=page.locator('#trace-models input[data-trace-model="'+modelId+'"]');await saved.waitFor();assert.equal(await saved.isChecked(),false);}

  }
  console.log('TITAN_POINT_CONTENT_POPULATED_PASS',JSON.stringify({models:Object.keys(m.models).length,displayed_rows:rows.length,source_rows:m.row_count,expiry:m.expires_at_utc}));
 }else{
  for(const id of ['tab-meteogram','tab-spread','tab-matrix','tab-models']){
   await page.locator('[data-workspace-view="'+id+'"]').click();
   assert.equal(await page.locator('#'+id).getAttribute('data-point-state'),'unavailable');
   assert(await page.locator('#'+id+' .point-empty').isVisible());
   assert.equal(await page.locator('#'+id+' .chart-panel:visible').count(),0);if(id==='tab-meteogram')assert(await page.locator('.unified-meteogram-panel').isVisible());
  }
  console.log('TITAN_POINT_CONTENT_UNAVAILABLE_PASS (not a populated forecast test)');
 }
 assert((await page.locator('#preview-safety-banner').textContent()).includes('withheld'));
 await page.close();
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
