'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const a=require('../docs/analysis-workspace.js');
assert.deepEqual(a.scales.map(s=>s.id),['global','synoptic','meso']);
assert.equal(new Set(a.sources.map(x=>x.id)).size,a.sources.length);
assert.equal(a.sources.length,10);
assert.equal(a.forScale('global').length,9);assert.equal(a.forScale('synoptic').length,1);
assert.equal(a.forScale('meso').length,0);assert.equal(a.forScale('local').length,0);
assert.equal(a.sources.filter(x=>x.url==='https://www.windy.com/menu').length,1);
for(const x of a.sources){
  assert.ok(x.source&&x.prompt&&x.type);
  if(x.url)assert.ok(new URL(x.url).protocol==='https:'||x.id==='awos');
  if(x.image){assert.equal(new URL(x.image).protocol,'https:');assert.ok(x.url);}
}
for(const id of ['awos','radar','obs','ir','satellite','clim'])assert.ok(!a.sources.some(x=>x.id===id));
const html=fs.readFileSync('docs/index.html','utf8');
for(const id of ['analysis-workspace','analysis-scales','analysis-cards','aviation-product-sources','aviation-chart-cards'])assert.equal((html.match(new RegExp('id="'+id+'"','g'))||[]).length,1);
assert.ok(html.includes('analysis-workspace.js'));
assert.ok(html.includes('Automated TAF withheld'));
assert.ok(a.aviationSources.some(x=>x.url.endsWith('sigwx_medium_level.php')));
assert.ok(a.aviationSources.some(x=>x.url.endsWith('sigwx_high_level.php')));
assert.ok(!a.aviationSources.some(x=>x.id==='sigmet'));assert.ok(html.includes('BMKG SIGMET'));
assert.ok(!html.includes('Manual observations and official source links'));
assert.ok(!html.includes('rason_wind_streamlines'));
for(const id of ['enso','iod','sst','mjo','waves','kelvin','regional-olr'])assert.ok(a.sources.find(x=>x.id===id).image);
const aviation=id=>a.aviationSources.find(x=>x.id===id);
assert.equal(a.chartUrl(aviation('sigwx-medium'),{date:'2026-12-02',hour:'12'}),'https://web-aviation.bmkg.go.id/storage/photos/2/sigwx_202612021200.png');
assert.equal(a.chartUrl(aviation('sigwx-high'),{date:'2026-12-02',hour:'18'}),'https://web-aviation.bmkg.go.id/model/highsigwx/20261202_1800_PGGE05_EGRR.png');
assert.equal(a.chartUrl(aviation('wafc-windtemp'),{level:'500',hour:'12'}),'https://web-aviation.bmkg.go.id/model/windtemp/500_12.png');
assert.equal(a.chartUrl(aviation('sigwx-high'),{date:'2026-02-30',hour:'00'}),null);
assert.equal(a.chartUrl(aviation('wafc-windtemp'),{level:'999',hour:'12'}),null);
assert.equal(a.chartUrl(a.sources.find(x=>x.id==='mjo'),{alternate:true,date:'2026-11-30'}),'https://www.bom.gov.au/clim_data/IDCK000080/mjo_rmm.daily.20261130.png');
console.log('TITAN analysis catalog and markup checks passed');

assert.ok(!html.includes('id="sigwx-image-panel"'));
// Satellite is now canonical in Observation & Nowcast, not duplicated in analysis.
assert.ok(!html.includes('id="regional-sat-status"'));
assert.ok(html.includes('id="remote-media"'));
