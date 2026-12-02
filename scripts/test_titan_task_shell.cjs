const assert=require('node:assert/strict');const {chromium}=require('playwright');
const selectSection=(p,id)=>p.locator('#mobile-section-select').isVisible().then(mobile=>mobile?p.locator('#mobile-section-select').selectOption(id):p.locator('.nav-links [data-tab="'+id+'"]').click());
(async()=>{const b=await chromium.launch();try{for(const [width,height] of [[360,640],[390,844],[768,1024],[1366,768],[1440,900],[1920,1080],[844,390]]){
const p=await b.newPage({viewport:{width,height}});await p.route('**/*',async r=>{const u=new URL(r.request().url());if(u.origin==='http://127.0.0.1:8765')return r.continue();if(u.href==='https://cdn.jsdelivr.net/npm/apexcharts@3.54.1/dist/apexcharts.min.js')return r.fulfill({path:require.resolve('apexcharts/dist/apexcharts.min.js'),contentType:'application/javascript'});return r.abort();});
await p.goto('http://127.0.0.1:8765/',{waitUntil:'domcontentloaded'});await p.waitForSelector('[data-workflow-step="observe"]',{state:'attached'});
assert.equal(await p.locator('.nav-links li[data-tab]:visible').count(),width<=900?0:7);assert.equal(await p.locator('#mobile-section-select').isVisible(),width<=900);assert.deepEqual(await p.locator('#mobile-section-select option').evaluateAll(xs=>xs.map(x=>x.value)),['tab-intel','tab-observations','tab-nowcast','tab-meteogram','tab-spatial','tab-climatology','tab-health']);assert(await p.locator('#aero-metar').isVisible());assert(!(await p.locator('.preview-controls').isVisible()));
await selectSection(p,'tab-observations');assert(await p.locator('#obs-status').isVisible());assert.equal(await p.locator('#obs-status').count(),1);assert(!(await p.locator('#remote-title').isVisible()));
await selectSection(p,'tab-nowcast');assert(await p.locator('#remote-title').isVisible());assert(!(await p.locator('#obs-status').isVisible()));
await selectSection(p,'tab-meteogram');assert(await p.locator('.preview-controls').isVisible());for(const id of ['tab-spread','tab-matrix','tab-models','tab-meteogram']){await p.locator('[data-workspace-view="'+id+'"]').click();assert(await p.locator('#'+id).isVisible());}
await p.locator('#global-handover').click();assert(await p.locator('#handover-dialog').evaluate(x=>x.open));await p.locator('#shift-evidence').fill('Local test');await p.locator('#handover-close').click();
await selectSection(p,'tab-intel');assert.equal(await p.locator('#shift-evidence').inputValue(),'Local test');assert(!(await p.locator('#taf-text-display').isVisible()));
if(width===1366){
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
 await p.locator('#global-handover').click();await p.locator('#shift-evidence').fill('Prior shift');await p.locator('#handover-close').click();
 await p.evaluate(()=>{const k='titan:wawp:shift-draft:v1',d=JSON.parse(sessionStorage.getItem(k));d.started=Date.now()-13*3600000;sessionStorage.setItem(k,JSON.stringify(d));});
 await p.reload({waitUntil:'domcontentloaded'});await p.waitForSelector('[data-workflow-step="observe"]',{state:'attached'});
 assert.equal(await p.locator('#shift-evidence').inputValue(),'');
 await selectSection(p,'tab-intel');
}
await p.waitForFunction(()=>/^in \d{2}:\d{2}:\d{2}$/.test(document.getElementById('shift-countdown').textContent));
await p.waitForFunction(()=>{const pane=document.querySelector('#tab-intel');return pane?.classList.contains('active')&&Number(getComputedStyle(pane).opacity)===1&&pane.querySelector('h2')?.getBoundingClientRect().height>0});assert(await p.locator('#tab-intel h2').isVisible());assert.equal(await p.locator('.nav-links li[data-tab]:visible.active').count(),width<=900?0:1);if(width<=900)assert.equal(await p.locator('#mobile-section-select').inputValue(),'tab-intel');else assert(await p.evaluate(()=>[...document.querySelectorAll('.nav-links li[data-tab]:not(.legacy-route)')].every(e=>e.scrollWidth<=e.clientWidth+1)),'Navigation labels must not be clipped');assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
if(width===1366){await p.locator('#theme-toggle').click();const contrast=await p.evaluate(()=>{const cs=getComputedStyle(document.documentElement);const lum=h=>{const v=h.trim().slice(1).match(/../g).map(x=>parseInt(x,16)/255).map(x=>x<=.04045?x/12.92:((x+.055)/1.055)**2.4);return .2126*v[0]+.7152*v[1]+.0722*v[2]};const bg=lum(cs.getPropertyValue('--col-base'));return ['--text-muted','--cyan','--amber','--green'].map(k=>{const fg=lum(cs.getPropertyValue(k));return (Math.max(bg,fg)+.05)/(Math.min(bg,fg)+.05)});});assert(contrast.every(x=>x>=4.5),JSON.stringify(contrast));console.log('TITAN_LIGHT_CONTRAST',JSON.stringify(contrast));await p.locator('#theme-toggle').click();}
await p.screenshot({animations:'disabled',path:'titan-review-screenshots/briefing-'+width+'x'+height+'.png'});await p.close();
}}finally{await b.close()}console.log('TITAN_TASK_SHELL_PASS 7 VIEWPORTS')})().catch(e=>{console.error(e);process.exit(1)});

