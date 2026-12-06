const assert = require('node:assert/strict');
const { chromium } = require('playwright');
const fs = require('node:fs');
const path = require('node:path');
const zlib = require('node:zlib');
const group = p=>JSON.parse(zlib.gunzipSync(fs.readFileSync(path.join(__dirname,'../docs/data/retrospective-'+p+'.json.gz')))).groups;
const temp=group('temperature_2m').core.all['12–24 h'];
const rain=group('precipitation');
const count=n=>n.toLocaleString('en-US');

async function main() {
  const browser = await chromium.launch({
    headless: true, executablePath: process.env.CHROMIUM_PATH || undefined,
    args: ['--no-sandbox']
  });
  const origin = process.env.TITAN_TEST_URL || 'http://127.0.0.1:8765';
  const stub = process.env.TITAN_TEST_STUB_APEX === '1';
  try {
    for (const width of [390, 1366]) {
      const page = await browser.newPage({ viewport: { width, height: 850 } });
      const errors = [];
      page.on('pageerror', error => errors.push(error.message));
      await page.route('**/*',route=>route.request().url().startsWith(origin)?route.continue():route.abort());
      await page.route('**/apexcharts*.js', async route => {
        if (route.request().url().startsWith(origin)) return route.continue();
        if (stub) return route.fulfill({contentType:'application/javascript',
          body:'window.ApexCharts=class {constructor(el,opts){this.el=el;this.opts=opts;}render(){this.el.innerHTML="<div class=apexcharts-canvas style=height:250px></div>";return Promise.resolve();}destroy(){this.el.replaceChildren();}updateOptions(){return Promise.resolve();}};'});
        return route.fulfill({path:require.resolve('apexcharts/dist/apexcharts.min.js'),contentType:'application/javascript'});
      });
      await page.goto(origin+'/#tab-verify', {waitUntil:'domcontentloaded'});
      await page.waitForFunction(()=>document.querySelector('#retro-hour-table tbody')?.rows.length===24);
      await page.locator('#retro-hour-chart .apexcharts-canvas').waitFor();
      assert((await page.locator('#retro-result').textContent()).includes(count(temp.overall.n)+' common'));
      const hour=temp.hours[6],cells=await page.locator('#retro-hour-table tbody tr').nth(6).locator('th,td').allTextContents();
      assert.deepEqual(cells.slice(0,4),['06:00',count(hour.n),count(hour.days),hour.scores.ECMWF_HRES.bias.toFixed(3)]);
      await page.locator('#retro-param').selectOption('precipitation');
      await page.waitForFunction(()=>document.querySelector('#retro-rain-note').textContent.includes('distinct days meeting'));
      assert((await page.locator('#retro-rain-note').textContent()).includes(rain.core.all['12–24 h'].overall.scores.ECMWF_HRES.wet_days+' distinct days'));
      await page.locator('#retro-season').selectOption('wet');
      await page.waitForFunction(n=>document.querySelector('#retro-result').textContent.includes(n+' common'),count(rain.core.wet['12–24 h'].overall.n));
      await page.locator('#retro-cohort').selectOption('all');
      await page.waitForFunction(n=>document.querySelector('#retro-result').textContent.includes(n+' common'),count(rain.all.wet['12–24 h'].overall.n));
      assert.equal(await page.locator('#retro-model option').count(),9);
      assert.equal(await page.locator('#prospective-readiness').count(),1);
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1), 'verification overflow at '+width);
      await page.locator('[data-workspace-view="tab-climatology"]').click();
      await page.waitForFunction(()=>document.querySelector('#clim-season-summary').textContent.includes('Highest rain frequency'));
      await page.locator('#clim-season-select').selectOption('wet');
      assert.match(await page.locator('#clim-season-summary').textContent(), /02:00 WITA/);
      await page.locator('#clim-season-select').selectOption('dry');
      assert.match(await page.locator('#clim-season-summary').textContent(), /15:00 WITA/);
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1), 'climatology overflow at '+width);
      await page.evaluate(()=>switchTab('tab-health'));
      await page.waitForFunction(()=>document.querySelector('#health-awos-current').textContent!=='Awaiting station status.');
      assert(await page.locator('#current-model-health').isVisible());
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1), 'health overflow at '+width);
      assert.deepEqual(errors,[]);
      await page.close();
      console.log('PASS retrospective controls, seasonal profile and health layout at '+width+'px');
    }
  } finally {
    await browser.close();
  }
}
main().catch(error=>{console.error(error);process.exitCode=1;});
