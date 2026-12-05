'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const { chromium } = require('playwright');

const base = 'http://127.0.0.1:8765';
const H = 3600000;
const now = Date.parse('2026-12-03T10:35:00Z');
const iso = t => new Date(t).toISOString();
const stamp = t => iso(t).slice(0,19) + 'Z';
const hour = Math.floor(now/H)*H;
const choices = ['baseline', 'console', 'desk', 'board'];
const titles = {baseline:'Current release',console:'Operations console',desk:'Flight desk',board:'Forecast board'};
const descriptions = {
  baseline:'Existing TITAN layout, for comparison.',
  console:'Compact instrument readings, with a dedicated source rail.',
  desk:'Light flight-desk surface with observation and forecast side by side.',
  board:'Forecast-focused section bands and a larger three-hour rainfall readout.'
};
const point = {
  metadata: {
    preview_manifest: {contract:'raw-model-preview-v1',status:'model_only',as_of_utc:iso(now-60000),expires_at_utc:iso(now+H),models:{GFS_GLOBAL:{}}},
    latest_data_pull_utc:iso(now-60000)
  },
  data:Array.from({length:24},(_,i)=>({
    Datetime:iso(hour+i*H+8*H).slice(0,19).replace('T',' '),
    Temperature:26+i*.1,Dewpoint:25,Wind:5,Gust:8,Rain:[0,0.2,1.2,0.1][i%4],
    Pressure:1011,'Wind Dir.':90,'Low Clouds':40,'Mid Clouds':30,'High Clouds':20,Model_Count:1
  }))
};
const awos = (at,dir,speed,temp=28,rain=0)=>({
  schema:'titan-local-awos-v1',station:'WAWP',source:'AWOSnet',
  observed_at_utc:stamp(at),retrieved_at_utc:stamp(at+1000),
  wind_average_minutes:2,wind_reference:'true',units_confirmed:true,
  wind_speed_kt:speed,wind_direction_deg:dir,temperature_c:temp,dewpoint_c:24,
  altimeter_setting_hpa:1011,rain_current_hour_mm:rain,relative_humidity_pct:80
});
const report = {...awos(now-2*60000,120,7),metar_text:'METAR WAWP 031025Z 12007KT CAVOK 28/24 Q1010=',metar_date_utc:'2026-12-03'};
const historyRows = Array.from({length:35},(_,i)=>awos(now-(34-i)*10*60000-2*60000,100+i%8*5,3+i%5,27+Math.sin(i/6)*1.3, i>20&&i<26?0.5:0));
const syntheticImage = '<svg xmlns="http://www.w3.org/2000/svg" width="900" height="560"><rect width="900" height="560" fill="#cbd5e1"/><text x="450" y="280" text-anchor="middle" font-size="28">Layout fixture — satellite image placeholder</text></svg>';
const out = 'titan-design-review';
fs.mkdirSync(out,{recursive:true});

async function render(browser, design, width, height) {
  const page = await browser.newPage({viewport:{width,height},colorScheme:'dark'});
  await page.clock.setFixedTime(now);
  await page.route('**/*', async route=>{
    const url = new URL(route.request().url());
    if(url.origin===base){
      if(url.pathname.endsWith('/taf_guidance.json'))return route.fulfill({json:point});
      if(url.pathname.startsWith('/data/'))return route.fulfill({status:404,body:'Unavailable fixture'});
      return route.continue();
    }
    if(url.href==='https://cdn.jsdelivr.net/npm/apexcharts@3.54.1/dist/apexcharts.min.js')
      return route.fulfill({path:require.resolve('apexcharts/dist/apexcharts.min.js'),contentType:'application/javascript'});
    if(url.pathname==='/awos')return route.fulfill({json:report,headers:{'Access-Control-Allow-Origin':'*'}});
    if(url.pathname==='/awos-history')return route.fulfill({headers:{'Access-Control-Allow-Origin':'*'},json:{
      schema:'titan-awos-history-v1',station:'WAWP',source:'AWOSnet',retention_hours:24,
      window_hours:Number(url.searchParams.get('hours')),generated_at_utc:stamp(now),
      wind_reference:'unverified_source_bearing',rows:historyRows,reports:[]
    }});
    if(url.pathname==='/IMAGE/HIMA/H08_EH_Indonesia.png')return route.fulfill({contentType:'image/svg+xml',body:syntheticImage});
    return route.abort();
  });
  await page.goto(base+'/?hours=24&tz=WITA'+(design==='baseline'?'':'&design='+design),{waitUntil:'domcontentloaded'});
  await page.waitForFunction(()=>document.getElementById('pull-status').textContent==='Current'&&document.getElementById('brief-qnh').textContent==='1010 hPa'&&document.querySelectorAll('#brief-history-tracks .awos-history-track').length===3);
  await page.waitForFunction(()=>document.getElementById('brief-compare-model-rain-1').textContent==='1.2 mm');
  assert.equal(await page.locator('#brief-compare-rain').textContent(),'0.0 mm');
  assert.equal(await page.locator('#design-review').isVisible(),design!=='baseline');
  const screen = await page.evaluate(()=>{
    const box = id=>{const r=document.getElementById(id).getBoundingClientRect();return {top:r.top,bottom:r.bottom};};
    return {rain:box('brief-rain'),wind:box('brief-wind'),sensor:box('brief-awos-time'),
      model:box('brief-compare-model-rain-2'),satellite:box('brief-review-ir'),overflow:document.documentElement.scrollWidth>innerWidth+1};
  });
  assert(!screen.overflow,JSON.stringify(screen));
  if(width===390)assert(screen.model.bottom<=height&&screen.satellite.bottom<=height,JSON.stringify(screen));
  if(width===1366&&design!=='baseline'){
    const utility=await page.locator('[data-tab="tab-health"]').boundingBox();
    const nav=await page.locator('.nav-links').boundingBox();
    assert(utility.y>=nav.y&&utility.y+utility.height<=nav.y+nav.height,JSON.stringify({utility,nav}));
  }
  assert.match(await page.locator('#preview-safety-banner').textContent(),/CURRENT POINT PREVIEW/);
  const key=design+'-'+width;
  console.log('TITAN_DESIGN_CONCEPT',key,JSON.stringify(screen));
  await page.screenshot({path:out+'/'+key+'.png',animations:'disabled'});
  if(design!=='baseline'){
    await page.locator('#brief-review-ir').click();
    await page.locator('#remote-media img').waitFor({state:'visible'});
    assert.match(await page.locator('#remote-status').textContent(),/printed time UNVERIFIED/);
    if(width===390) {
      const status=await page.locator('#remote-status').boundingBox();
      assert(status.y>=0&&status.y+status.height<=height,JSON.stringify(status));
    }
    const choose=id=>width===390?page.locator('#mobile-section-select').selectOption(id):page.locator('.nav-links [data-tab="'+id+'"]').click();
    await choose('tab-observations');
    await page.waitForFunction(()=>document.querySelectorAll('#awos-history-tracks .awos-history-track').length===6);
    if(width===390){
      await page.locator('#awos-track-select').selectOption('1');
      assert.match(await page.locator('#awos-history-tracks .awos-history-track:visible h4').textContent(),/Wind speed/);
    }
    await choose('tab-intel');
    const next=choices[choices.indexOf(design)===3?1:choices.indexOf(design)+1];
    await page.locator('#design-concept').selectOption(next);
    assert.equal(await page.locator('html').getAttribute('data-design'),next);
    assert.equal(await page.locator('#brief-compare-model-rain-1').textContent(),'1.2 mm');
  }
  await page.close();
}

function gallery(){
  const cards=choices.map(key=>{
    const images=[1366,390].map(width=>'<figure><figcaption>'+width+' px · '+(width===390?'phone':'desktop')+'</figcaption><img alt="'+titles[key]+' at '+width+' pixels" src="data:image/png;base64,'+fs.readFileSync(out+'/'+key+'-'+width+'.png').toString('base64')+'"></figure>').join('');
    return '<section><h2>'+titles[key]+'</h2><p>'+descriptions[key]+'</p><div class="views">'+images+'</div></section>';
  }).join('');
  fs.writeFileSync(out+'/TITAN_Design_Concepts.html','<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>TITAN design concepts</title><style>body{font-family:system-ui,sans-serif;margin:0;background:#eef2f5;color:#182b3d}main{max-width:1600px;margin:auto;padding:24px}h1{margin:0;font-size:30px}h2{margin:0;font-size:22px}p{line-height:1.5}section{background:white;border:1px solid #c8d2dd;padding:18px;margin-top:18px;border-radius:8px}.views{display:grid;grid-template-columns:minmax(0,3.5fr) minmax(180px,1fr);gap:16px;align-items:start}figure{margin:0}figcaption{font-size:14px;font-weight:600;margin-bottom:6px}img{width:100%;height:auto;display:block;border:1px solid #c8d2dd}nav{display:flex;gap:12px;flex-wrap:wrap}nav a{color:#174979} @media(max-width:720px){main{padding:10px}.views{grid-template-columns:1fr}figure:nth-child(2){max-width:390px}}</style><main><h1>TITAN design exploration</h1><p>Eight same-data screenshots from the existing dashboard code. All forecast and AWOS values are synthetic test fixtures; this is a visual review, not a weather report. Choose a design after comparing the desktop and phone views.</p>'+cards+'</main></html>');
}
(async()=>{
  const browser=await chromium.launch();
  try{for(const design of choices)for(const [w,h] of [[1366,768],[390,844]])await render(browser,design,w,h);gallery();}
  finally{await browser.close();}
  console.log('TITAN_DESIGN_CONCEPTS_PASS');
})().catch(e=>{console.error(e);process.exit(1);});
