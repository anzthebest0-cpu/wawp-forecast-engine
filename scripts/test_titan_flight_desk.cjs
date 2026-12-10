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
const themes = ['dark', 'light'];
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
const out = 'titan-flight-desk-review';
fs.mkdirSync(out,{recursive:true});

async function render(browser, theme, width, height) {
  const page = await browser.newPage({viewport:{width,height},colorScheme:'dark'});
  let satelliteRequests=0;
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
    if(url.hostname==='embed.windy.com'){
      satelliteRequests++;
      assert.equal(url.searchParams.get('overlay'),'satellite');
      assert.equal(url.searchParams.has('marker'),false);
      return route.fulfill({contentType:'text/html',body:'<button>Playback fixture</button>'});
    }
    return route.abort();
  });
  await page.goto(base+'/?hours=24&tz=WITA',{waitUntil:'domcontentloaded'});
  await page.waitForFunction(()=>document.getElementById('pull-status').textContent==='Current'&&document.getElementById('brief-qnh').textContent==='1010 hPa'&&document.querySelectorAll('#brief-history-tracks .evolution-metric').length===4);
  assert.equal(await page.locator('#brief-history-tracks .awos-history-track').count(),0,'Briefing must not duplicate full history tracks');
  assert.equal(await page.locator('#brief-history-tracks [data-metric="temperature_c"] strong').textContent(),((historyRows.at(-1).temperature_c-historyRows.at(-4).temperature_c)>0?'+':'')+(historyRows.at(-1).temperature_c-historyRows.at(-4).temperature_c).toFixed(1)+' °C');
  assert.equal(await page.locator('#brief-history-tracks [data-metric="direction"] strong').textContent(),'—','Sparse ten-minute samples do not supply a 15-minute endpoint');
  assert.equal(await page.locator('#tab-intel #brief-comparison').count(),0);
  assert.equal(await page.locator('#brief-rain').textContent(),'0 mm');
  assert.equal(await page.locator('#design-review').count(),0);
  if(theme==='light')await page.locator('#theme-toggle').click();
  assert.equal(await page.locator('html').evaluate(el=>el.classList.contains('light-mode')),theme==='light');
  assert.equal(await page.locator('#theme-toggle').getAttribute('aria-label'),theme==='light'?'Switch to dark mode':'Switch to light mode');
  assert.equal(await page.evaluate(()=>getComputedStyle(document.documentElement).getPropertyValue('--col-base').trim()),theme==='light'?'#f3f3ef':'#101d20');
  const contrast=await page.evaluate(()=>{
    const css=getComputedStyle(document.documentElement);
    const luminance=hex=>{
      const values=hex.trim().slice(1).match(/../g).map(x=>parseInt(x,16)/255);
      return values.map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4).reduce((a,v,i)=>a+v*[.2126,.7152,.0722][i],0);
    };
    return ['--text-primary','--text-secondary','--text-muted','--cyan','--amber','--crimson','--green'].map(key=>{
      const a=luminance(css.getPropertyValue(key)), b=luminance(css.getPropertyValue('--col-surface-3'));
      return (Math.max(a,b)+.05)/(Math.min(a,b)+.05);
    });
  });
  assert(contrast.every(value=>value>=4.5),JSON.stringify(contrast));
  const screen = await page.evaluate(()=>{
    const box = id=>{const r=document.getElementById(id).getBoundingClientRect();return {top:r.top,bottom:r.bottom};};
    return {rain:box('brief-rain'),wind:box('brief-wind'),sensor:box('brief-awos-time'),
      report:box('brief-qnh'),satellite:box('brief-satellite-map'),overflow:document.documentElement.scrollWidth>innerWidth+1};
  });
  assert(!screen.overflow,JSON.stringify(screen));
  if(width===390)assert(screen.report.bottom<=height&&screen.satellite.bottom<=height*1.65,JSON.stringify(screen));
  else assert(screen.satellite.bottom<=height,JSON.stringify(screen));
  if(width===1366){
    const utility=await page.locator('[data-tab="tab-health"]').boundingBox();
    const nav=await page.locator('.nav-links').boundingBox();
    assert(utility.y>=nav.y&&utility.y+utility.height<=nav.y+nav.height,JSON.stringify({utility,nav}));
  }
  assert.match(await page.locator('#preview-safety-banner').textContent(),/CURRENT POINT PREVIEW/);
  const key=theme+'-'+width;
  console.log('TITAN_FLIGHT_DESK',key,JSON.stringify(screen),JSON.stringify(contrast));
  await page.screenshot({path:out+'/'+key+'.png',animations:'disabled'});
  {
    const station=page.locator('.brief-station'),satelliteCard=page.locator('.brief-satellite');
    assert.equal(await page.locator('#brief-awos-time').textContent(),'18:33 WITA');
    assert.equal(await page.locator('#brief-awos-time').getAttribute('datetime'),stamp(now-120000));
    assert.equal(await page.locator('#brief-report-time').textContent(),'18:25 WITA');
    assert.equal(await page.locator('#brief-tt').textContent(),'28 / 24\u00a0°C');
    if(width>=1260){
      const cards=await Promise.all([station,satelliteCard].map(card=>card.boundingBox()));
      assert(cards.every(card=>Math.abs(card.y-cards[0].y)<=1&&Math.abs(card.height-cards[0].height)<=1),JSON.stringify(cards));
    }
    const satellite=page.locator('#brief-satellite-map');
    const map=page.frameLocator('#brief-satellite-map');
    await map.getByRole('button',{name:'Playback fixture'}).waitFor();
    assert.equal(satelliteRequests,1,'Briefing must load the satellite without a launch action');
    assert.equal(await page.locator('.brief-satellite :is(a,button),#brief-satellite-dialog,.brief-shortcuts').count(),0);
    const bounds=await satellite.boundingBox();
    assert(bounds.height>=245&&bounds.height<=390&&bounds.width>300,JSON.stringify(bounds));
    const choose=async id=>{const primary=id==='tab-observations'?'tab-intel':id;if(width===390)await page.locator('#mobile-section-select').selectOption(primary);else await page.locator('.nav-links [data-tab="'+primary+'"]').click();if(id==='tab-observations')await page.locator('#brief-station-details').click();};
    await choose('tab-observations');
    assert(!(await satellite.isVisible()));
    await page.waitForFunction(()=>document.querySelectorAll('#awos-history-tracks .awos-history-track').length===6);
    if(width===390){
      await page.locator('#awos-track-select').selectOption('1');
      assert.match(await page.locator('#awos-history-tracks .awos-history-track:visible h4').textContent(),/Wind speed/);
    }
    await page.screenshot({path:out+'/'+key+'-station.png',animations:'disabled'});
    for(const id of ['tab-meteogram','tab-spatial','tab-climatology','tab-health']){
      await choose(id);
      assert(await page.locator('#'+id).isVisible(),id);
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),id+' overflow');
      await page.screenshot({path:out+'/'+key+'-'+id+'.png',animations:'disabled'});
    }
    await choose('tab-intel');
    await map.getByRole('button',{name:'Playback fixture'}).waitFor();
    assert.equal(satelliteRequests,1,'Returning to Briefing should reuse the map');
    assert.equal(await page.locator('#tab-intel #brief-comparison').count(),0);
    if(theme==='light'){
      await page.reload({waitUntil:'domcontentloaded'});
      await page.waitForFunction(()=>document.documentElement.classList.contains('light-mode')&&document.getElementById('theme-toggle').textContent==='Dark');
      assert.equal(await page.locator('#theme-toggle').getAttribute('aria-label'),'Switch to dark mode');
    }
  }
  await page.close();
}

(async()=>{
  const browser=await chromium.launch();
  try{for(const theme of themes)for(const [w,h] of [[1366,768],[390,844]])await render(browser,theme,w,h);}
  finally{await browser.close();}
  console.log('TITAN_FLIGHT_DESK_PASS');
})().catch(e=>{console.error(e);process.exit(1);});
