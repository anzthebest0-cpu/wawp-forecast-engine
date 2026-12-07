const assert=require('node:assert/strict');const {chromium}=require('playwright');
const {tafSchedule}=require('../docs/forecast-workflow.js');
for(const [at,start,open] of [
 ['2026-12-05T22:59:59Z','2026-12-05T23:00:00Z',false],
 ['2026-12-05T23:00:00Z','2026-12-05T23:00:00Z',true],
 ['2026-12-05T23:15:00Z','2026-12-05T23:00:00Z',true],
 ['2026-12-05T23:15:01Z','2026-12-06T05:00:00Z',false],
 ['2026-12-06T05:01:00Z','2026-12-06T05:00:00Z',true],
 ['2026-12-06T17:14:59Z','2026-12-06T17:00:00Z',true]
]){const s=tafSchedule(Date.parse(at));assert.equal(s.start,Date.parse(start));assert.equal(s.open,open);assert.equal(s.end-s.start,900000);assert.equal(s.validFrom-s.start,3600000);assert.equal(s.validTo-s.validFrom,86400000);}
const selectSection=async(p,id)=>{const primary=id==='tab-observations'?'tab-intel':id;if(await p.locator('#mobile-section-select').isVisible())await p.locator('#mobile-section-select').selectOption(primary);else await p.locator('.nav-links [data-tab="'+primary+'"]').click();if(id==='tab-observations')await p.locator('#brief-station-details').click();};
(async()=>{const b=await chromium.launch();try{for(const [width,height] of [[360,640],[390,844],[768,1024],[1366,768],[1440,900],[1920,1080],[844,390]]){
const p=await b.newPage({viewport:{width,height}});await p.route('**/*',async r=>{const u=new URL(r.request().url());if(u.origin==='http://127.0.0.1:8765')return r.continue();if(u.href==='https://cdn.jsdelivr.net/npm/apexcharts@3.54.1/dist/apexcharts.min.js')return r.fulfill({path:require.resolve('apexcharts/dist/apexcharts.min.js'),contentType:'application/javascript'});return r.abort();});
await p.goto('http://127.0.0.1:8765/',{waitUntil:'domcontentloaded'});await p.waitForSelector('[data-workflow-step="observe"]',{state:'attached'});
const primarySections=['tab-intel','tab-nowcast','tab-spatial','tab-meteogram','tab-climatology','tab-health'];
assert.equal(await p.locator('.nav-links li[data-tab]:visible').count(),width<=900?0:6);assert.equal(await p.locator('#mobile-section-select').isVisible(),width<=900);assert.deepEqual(await p.locator('#mobile-section-select option').evaluateAll(xs=>xs.map(x=>x.value)),primarySections);assert.deepEqual(await p.locator('.nav-links li[data-tab]:not(.legacy-route)').evaluateAll(xs=>xs.map(x=>x.dataset.tab)),primarySections);assert.equal(await p.locator('.nav-links [data-tab="tab-observations"]').isVisible(),false);assert(await p.locator('#aero-metar').isVisible());assert(!(await p.locator('.preview-controls').isVisible()));assert(!(await p.locator('#workspace-subnav').isVisible()));
await p.locator('#brief-station-details').click();assert(await p.locator('#obs-status').isVisible());assert.equal(await p.locator('#obs-status').count(),1);assert(!(await p.locator('#remote-title').isVisible()));assert.equal(await p.evaluate(()=>location.hash),'#tab-observations');assert.equal(await p.locator('#mobile-section-select').inputValue(),'tab-intel');assert.equal(await p.locator('.nav-links [data-tab="tab-intel"]').getAttribute('aria-current'),'page');assert.equal(await p.locator('[data-workspace-view="tab-observations"]').getAttribute('aria-pressed'),'true');
if(width===390||width===1366){await p.reload({waitUntil:'domcontentloaded'});assert(await p.locator('#obs-status').isVisible());assert.equal(await p.locator('#mobile-section-select').inputValue(),'tab-intel');}
await p.locator('[data-workspace-view="tab-intel"]').click();assert(await p.locator('#brief-station-details').isVisible());assert(!(await p.locator('#workspace-subnav').isVisible()));
await p.locator('[data-workflow-step="observe"]').click();assert(await p.locator('#obs-status').isVisible());
await selectSection(p,'tab-nowcast');assert(await p.locator('#remote-title').isVisible());assert(!(await p.locator('#obs-status').isVisible()));
await selectSection(p,'tab-meteogram');assert(await p.locator('.preview-controls').isVisible());for(const id of ['tab-spread','tab-matrix','tab-models','tab-meteogram']){await p.locator('[data-workspace-view="'+id+'"]').click();assert(await p.locator('#'+id).isVisible());}
await p.locator('#global-handover').click();assert(await p.locator('#handover-dialog').evaluate(x=>x.open));await p.locator('#shift-evidence').fill('Local test');await p.locator('#handover-close').click();
await selectSection(p,'tab-intel');assert.equal(await p.locator('#shift-evidence').inputValue(),'Local test');assert(!(await p.locator('#taf-text-display').isVisible()));
assert.deepEqual(await p.locator('[data-workflow-step]').evaluateAll(xs=>xs.map(x=>x.dataset.workflowStep)),['handover','observe','nowcast','atmosphere','point','prepare','review']);
await p.locator('[data-workflow-step="nowcast"]').click();assert(await p.locator('#tab-nowcast').isVisible());await selectSection(p,'tab-intel');
await p.locator('#open-taf-prep').click();assert(await p.locator('#handover-dialog').evaluate(x=>x.open));assert(await p.locator('#shift-base-wind').isVisible());await p.locator('#shift-base-wind').fill('120 / 7 kt');await p.locator('#shift-add-change').click();await p.locator('[data-change-field="window"]').fill('06 Dec 06–09 UTC');await p.locator('[data-change-field="weather"]').fill('SHRA');assert(await p.locator('#handover-dialog').evaluate(x=>x.scrollWidth<=x.clientWidth+1));await p.locator('#handover-close').click();
if(width===1366){
 await p.reload({waitUntil:'domcontentloaded'});await p.waitForSelector('[data-workflow-step="observe"]',{state:'attached'});assert.equal(await p.locator('#shift-base-wind').inputValue(),'120 / 7 kt');assert.equal(await p.locator('[data-change-field="window"]').inputValue(),'06 Dec 06–09 UTC');
 await p.clock.setFixedTime(Date.parse('2026-12-06T05:01:00Z'));await p.waitForFunction(()=>document.getElementById('shift-countdown').textContent==='closes in 00:14:00');assert.match(await p.locator('#next-taf-issuance-label').textContent(),/13:00 WITA.*13:15 WITA/);assert.match(await p.locator('#taf-cycle-validity').textContent(),/2026-12-06 06:00 UTC.*2026-12-07 06:00 UTC/);
 await selectSection(p,'tab-meteogram');
 await p.evaluate(()=>window.__titanSettingsProof='same document');await p.locator('#preview-hours').selectOption('12');await p.waitForURL(u=>u.searchParams.get('hours')==='12');
 await p.waitForSelector('[data-workflow-step="observe"]',{state:'attached'});
 assert.equal(await p.locator('#shift-evidence').inputValue(),'Local test');
 await selectSection(p,'tab-meteogram');
 await p.locator('#preview-zone').selectOption('UTC');await p.waitForURL(u=>u.searchParams.get('tz')==='UTC');assert.equal(await p.evaluate(()=>window.__titanSettingsProof),'same document');
 await p.waitForSelector('[data-workflow-step="observe"]',{state:'attached'});
 assert.equal(await p.locator('#shift-evidence').inputValue(),'Local test');
 await p.locator('#global-handover').click();await p.locator('#shift-reset').click();await p.locator('#handover-close').click();
 await p.reload({waitUntil:'domcontentloaded'});await p.waitForSelector('[data-workflow-step="observe"]',{state:'attached'});
 assert.equal(await p.locator('#shift-evidence').inputValue(),'');
 assert.equal(await p.locator('#shift-base-wind').inputValue(),'');assert.equal(await p.locator('.taf-change-row [data-change-field]').count(),0);
 await p.locator('#global-handover').click();await p.locator('#shift-evidence').fill('Prior shift');await p.locator('#handover-close').click();
 await p.evaluate(()=>{const k='titan:wawp:shift-draft:v1',d=JSON.parse(sessionStorage.getItem(k));d.started=Date.now()-13*3600000;sessionStorage.setItem(k,JSON.stringify(d));});
 await p.reload({waitUntil:'domcontentloaded'});await p.waitForSelector('[data-workflow-step="observe"]',{state:'attached'});
 assert.equal(await p.locator('#shift-evidence').inputValue(),'');
 await selectSection(p,'tab-intel');
}
await p.waitForFunction(()=>/^(closes )?in \d{2}:\d{2}:\d{2}$/.test(document.getElementById('shift-countdown').textContent));
await p.waitForFunction(()=>{const pane=document.querySelector('#tab-intel');return pane?.classList.contains('active')&&Number(getComputedStyle(pane).opacity)===1&&pane.querySelector('h2')?.getBoundingClientRect().height>0});assert(await p.locator('#tab-intel h2').isVisible());assert.equal(await p.locator('.nav-links li[data-tab]:visible.active').count(),width<=900?0:1);if(width<=900)assert.equal(await p.locator('#mobile-section-select').inputValue(),'tab-intel');else assert(await p.evaluate(()=>[...document.querySelectorAll('.nav-links li[data-tab]:not(.legacy-route)')].every(e=>e.scrollWidth<=e.clientWidth+1)),'Navigation labels must not be clipped');assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
if(width===1366){await p.locator('#theme-toggle').click();const contrast=await p.evaluate(()=>{const cs=getComputedStyle(document.documentElement);const lum=h=>{const v=h.trim().slice(1).match(/../g).map(x=>parseInt(x,16)/255).map(x=>x<=.04045?x/12.92:((x+.055)/1.055)**2.4);return .2126*v[0]+.7152*v[1]+.0722*v[2]};const bg=lum(cs.getPropertyValue('--col-base'));return ['--text-muted','--cyan','--amber','--green'].map(k=>{const fg=lum(cs.getPropertyValue(k));return (Math.max(bg,fg)+.05)/(Math.min(bg,fg)+.05)});});assert(contrast.every(x=>x>=4.5),JSON.stringify(contrast));console.log('TITAN_LIGHT_CONTRAST',JSON.stringify(contrast));await p.locator('#theme-toggle').click();}
await p.screenshot({animations:'disabled',path:'titan-review-screenshots/briefing-'+width+'x'+height+'.png'});await p.close();
}}finally{await b.close()}console.log('TITAN_TASK_SHELL_PASS 7 VIEWPORTS')})().catch(e=>{console.error(e);process.exit(1)});

