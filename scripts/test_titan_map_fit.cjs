const {chromium}=require("playwright");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const base="http://127.0.0.1:8765";
const html=fs.readFileSync("scripts/titan_public_preview.html","utf8");
// Synthetic geometry fixture only. Never use these images as weather guidance.
const init=new Date(Date.now()-3600000).toISOString(),a=new Date(Date.now()+3600000).toISOString(),b=new Date(Date.now()+7200000).toISOString();
const models=["gfs","ifs"],catalog={labels:{gfs:"GFS",ifs:"IFS"},products:{rain:{title:"Synthetic rain geometry",unit:"mm"}},report:{domains:["kolaka"],sources:Object.fromEntries(models.map(m=>[m,{cycle:init}]))},comparisons:[a,b].map((t,i)=>({product:"rain",domain:"kolaka",valid_utc:t,window_utc:[new Date(Date.parse(t)-3600000).toISOString(),t],panels:models.map(m=>({model:m,init_utc:init,valid_utc:t,lead:i+2,qc:[],path:"fixture.svg",dimensions:[1280,960]}))}))};
const raster='<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="960"><rect width="1280" height="960" fill="white"/><rect x="100" y="80" width="1080" height="740" fill="#a9c9df"/><rect x="100" y="880" width="1080" height="35" fill="#345578"/><text x="100" y="940" font-size="30">SYNTHETIC GEOMETRY ONLY — legend</text></svg>';
(async()=>{const browser=await chromium.launch();try{
 for(const [width,height] of [[390,544],[784,601],[1126,604],[1680,930],[1920,1290]]){
  const p=await browser.newPage({viewport:{width,height}}),errors=[];
  p.on("pageerror",e=>errors.push(e.message));
  await p.route("**/*",r=>{const u=new URL(r.request().url());if(u.origin!==base)return r.abort();if(u.pathname==="/titan/")return r.fulfill({contentType:"text/html",body:html});if(u.pathname.endsWith("/catalog.js"))return r.fulfill({contentType:"application/javascript",body:"window.TITAN_CATALOG="+JSON.stringify(catalog)});if(u.pathname.endsWith("/fixture.svg"))return r.fulfill({contentType:"image/svg+xml",body:raster});return r.abort();});
  await p.goto(base+"/titan/?embedded=1&theme=dark");
  const img=p.locator("#panels img").first();
  await img.evaluate(async x=>{await x.decode();await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));});
  assert.equal(await p.locator("#control-rail").isVisible(),width>=850);
  const fit=await img.evaluate(x=>{const r=x.getBoundingClientRect();return {top:r.top,bottom:r.bottom,height:r.height,width:r.width,viewport:innerHeight,ratio:r.width/r.height,native:x.naturalWidth/x.naturalHeight};});
  assert(fit.top>=0&&fit.bottom<=height+2&&fit.height>=160&&Math.abs(fit.ratio-fit.native)<.03,JSON.stringify({width,...fit}));
  assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  console.log("TITAN_MAP_FIT_FIXTURE",width,height,JSON.stringify(fit));
  if(width<850){await p.locator("#map-zoom").click();assert(await p.locator("#zoom").evaluate(x=>x.open));await p.locator("#close").click();}
  await p.screenshot({path:"titan-review-screenshots/map-fit-"+width+"x"+height+".png"});
  const first=await p.locator("#valid").inputValue();await p.locator("#map-next").click();assert.notEqual(await p.locator("#valid").inputValue(),first);
  await p.locator("#map-prev").click();assert.equal(await p.locator("#valid").inputValue(),first);
  if(width<850)await p.locator("#map-expand").click();
  assert(await p.locator("#control-rail").isVisible());
  await p.locator("#dual").click();assert.equal(await p.locator("#panels article").count(),2);
  await p.locator("#focus").click();await p.locator("#panels .map").click();assert(await p.locator("#zoom").evaluate(x=>x.open));
  await p.locator("#plus").click();assert.equal(await p.locator("#zoom-level").textContent(),"150%");
  await p.locator("#close").click();assert.deepEqual(errors,[]);const requested=new Date(Date.parse(a)+600000).toISOString();await p.goto(base+"/titan/?embedded=1&theme=dark#"+new URLSearchParams({product:"rain",domain:"kolaka",time:requested,window:"[]",requested}));await p.waitForFunction(()=>document.getElementById("map-valid-status").textContent.includes("offset -10 min"));assert.match(await p.locator("#map-valid-status").textContent(),/Spatial accumulation 1 h/);await p.close();
 }
}finally{await browser.close()}console.log("TITAN_MAP_FIT_FIXTURE_PASS")})().catch(e=>{console.error(e);process.exit(1)});

